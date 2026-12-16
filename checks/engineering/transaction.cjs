// Inject a real failing INSERT into the local transaction without changing DB objects.
const assert = require('node:assert/strict');
const fs = require('node:fs'),
  path = require('node:path');
const root = path.resolve(__dirname, '../..');
process.chdir(path.join(root, 'st_builder_backend'));
const conf = JSON.parse(fs.readFileSync(path.join(root, '.local/secrets.json')));
const accounts = JSON.parse(fs.readFileSync(path.join(process.env.CH4_DIR, 'client.json')));
process.env.DATABASE_URL =
  'postgresql://st_local:' +
  conf.db +
  '@127.0.0.1:' +
  (process.env.PG_LOCAL_PORT || 55434) +
  '/st_builder_r0';
process.env.ENGINEERING_STORE = path.join(root, '.local/engineering');
const { PrismaClient } = require('../../st_builder_backend/node_modules/@prisma/client');
const { Revisions } = require('../../st_builder_backend/dist/engineering/revisions');
const { EngineeringStore } = require('../../st_builder_backend/dist/engineering/storage');
const db = new PrismaClient();
const { normalize, defaults } = require('../../st_builder_backend/dist/engineering/contracts');
const { releasedHeads } = require('../../st_builder_backend/dist/engineering/sources');
async function verify() {
  const [unit] = normalize({ flow_l_s: '25' }, [{ name: 'Подача', field: 'flow_l_s', rawUnit: 'л/с' }]);
  assert.equal(unit.value, '90');
  assert.throws(
    () => normalize({ flow: '25' }, [{ name: 'Подача', field: 'flow', rawUnit: '?' }]),
    /UNIT/,
  );
  const sample = ['A', 'B'].map((number) => ({
    name: 'Same name',
    number,
    version: 'A',
    status: 'RELEASED',
    releaseDate: '2026-12-17T01:00:00Z',
  }));
  assert.deepEqual(
    releasedHeads(sample, [], 1).map((x) => x.number),
    ['A', 'B'],
  );
  const siteId = accounts.site;
  const current = await db.publication.findMany({
    where: { siteId, supersededAt: null },
    orderBy: { id: 'asc' },
  });
  const r = await db.productRevision.findFirstOrThrow({
    where: { state: 'READY', product: { siteId, code: 'NA-100' } },
  });
  const site = await db.usersSites.findUniqueOrThrow({ where: { id: siteId } });
  const real = new Revisions(db, new EngineeringStore());
  const base = await real.catalog(accounts.slug);
  let failed = false;
  const wrap = new Proxy(db, {
    get(obj, key) {
      if (key !== '$transaction') return obj[key];
      return (callback) =>
        db.$transaction((tx) =>
          callback(
            new Proxy(tx, {
              get(tx, k) {
                if (k !== 'publication') return tx[k];
                return new Proxy(tx.publication, {
                  get(o, k) {
                    if (k !== 'create') return o[k];
                    return async (args) => {
                      assert.equal(
                        await tx.publication.count({
                          where: { siteId, productId: r.productId, supersededAt: null },
                        }),
                        0,
                      );
                      try {
                        return await tx.publication.create({ data: { ...args.data, revisionId: -1 } });
                      } catch (err) {
                        failed = err.code === 'P2003';
                        throw err;
                      }
                    };
                  },
                });
              },
            }),
          ),
        );
    },
  });
  await assert.rejects(() =>
    new Revisions(wrap, new EngineeringStore()).decide(siteId, site.user_id, r.id, 'publish'),
  );
  assert(failed);
  assert.deepEqual(await real.catalog(accounts.slug), base);
  const after = await db.publication.findMany({
    where: { siteId, supersededAt: null },
    orderBy: { id: 'asc' },
  });
  assert.deepEqual(current, after);
  const files = base.items.flatMap((i) => i.files);
  for (const f of files) {
    const response = await fetch('http://127.0.0.1:3100' + f.url);
    assert(response.ok);
    assert.equal(
      require('node:crypto')
        .createHash('sha256')
        .update(Buffer.from(await response.arrayBuffer()))
        .digest('hex'),
      f.sha256,
    );
  }
  console.log(
    JSON.stringify({
      utc: new Date(),
      K3: unit,
      K6: 'equal timestamps across two local pages',
      K11: 'P2003 within transaction',
      unchanged: files.length,
      publications: after.map((p) => p.id),
    }),
  );
}
verify()
  .catch((e) => {
    console.error(e.message.slice(-260));
    process.exitCode = 1;
  })
  .finally(() => db.$disconnect());
