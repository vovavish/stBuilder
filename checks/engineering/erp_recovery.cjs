// Read-only reconciliation test. Pretend the HTTP reply to a completed POST was lost.
const { ERPNext } = require('../../st_builder_backend/dist/engineering/commerce');
const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..'),
  work = process.env.CH4_DIR;
const read = (p) => JSON.parse(fs.readFileSync(p, 'utf8'));
const secret = read(path.join(root, '.local/secrets.json'));
const { PrismaClient } = require('../../st_builder_backend/node_modules/@prisma/client');
const db = new PrismaClient({
  datasourceUrl:
    'postgresql://st_local:' +
    secret.db +
    '@127.0.0.1:' +
    (process.env.PG_LOCAL_PORT || '55434') +
    '/st_builder_r0',
});
async function check() {
  const config = read(path.join(work, 'erp.json'));
  const api = new ERPNext(config);
  const key = fs.readFileSync(path.join(work, 'request-id'), 'utf8');
  const request = await db.customerRequest.findFirstOrThrow({ where: { externalKey: key } });
  assert(request.orderNo);
  const original = api.request.bind(api);
  let posts = 0;
  api.request = async function (type, params, body) {
    if (body) posts++;
    return original(type, params, body);
  };
  const number = await api.draft(request.id, 'PUMP-100', 2, 'test@example.org', 85000);
  assert.equal(number, request.orderNo);
  assert.equal(posts, 0);
  const erpRows = await api.find('Sales Order', { custom_site_request: request.id }, [
    'name',
    'docstatus',
    'grand_total',
    'total_qty',
  ]);
  assert.equal(erpRows.length, 1);
  assert.equal(erpRows[0].docstatus, 0);
  console.log(
    JSON.stringify({
      utc: new Date(),
      keyLookup: 'existing draft, no local order number passed to adapter',
      posts,
      erpRows,
    }),
  );
}
check()
  .catch((e) => {
    console.error(e.message.slice(-100));
    process.exitCode = 1;
  })
  .finally(() => db.$disconnect());
