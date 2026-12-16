// Local R1 DocDokuPLM 2.6.2 extension. No database port is exposed.
const { spawn } = require('node:child_process');
const { readFileSync } = require('node:fs');
const { join, resolve } = require('node:path');
const { randomBytes } = require('node:crypto');
const { createInterface } = require('node:readline');
const root = resolve(__dirname, '../..');
const local = join(root, '.local');
const { PrismaClient } = require('../../st_builder_backend/node_modules/@prisma/client');
const read = (path) => JSON.parse(readFileSync(path, 'utf8'));
const secret = read(join(local, 'secrets.json'));
const db = new PrismaClient({
  datasourceUrl:
    'postgresql://st_local:' +
    secret.db +
    '@127.0.0.1:' +
    (process.env.PG_LOCAL_PORT || '55434') +
    '/st_builder_r0',
});
const sourceId = Number(process.argv[2]);
const demo = process.argv.includes('--test');
if (process.env.RELAY_LOG)
  console.log = (message) => require('node:fs').appendFileSync(process.env.RELAY_LOG, message + '\n');
const endpoint =
  'http://127.0.0.1:' + (process.env.API_LOCAL_PORT || 3100) + '/engineering/events/' + sourceId;
async function main() {
  const source = await db.engineeringSource.findFirstOrThrow({
    where: { id: sourceId, kind: 'PDM', mode: 'A3' },
  });
  await db.$disconnect();
  const { eventToken, space } = read(join(local, 'engineering', 'credentials', source.credentialRef));
  if (!/^CAT[A-Z0-9]{8}$/.test(space) || space !== source.externalSpace)
    throw Error('Only a chapter-4 test workspace is allowed');
  const key = 'vkr4_' + randomBytes(6).toString('hex');
  const child = spawn(
    'wsl.exe',
    [
      '-d',
      'stBuilder-DocDoku-R1',
      '--exec',
      'sh',
      '-c',
      'cd /opt/plm-r1 && docker compose exec -T db psql -X -qAt -v ON_ERROR_STOP=1 -U plm_r1 -d docdokuplm',
    ],
    { windowsHide: true },
  );
  function sql(s) {
    child.stdin.write(s + '\n');
  }
  const done = new Promise((resolve) => child.on('exit', resolve));
  let closing = false;
  const close = () => {
    if (closing) return;
    closing = true;
    sql(
      'UNLISTEN ' +
        key +
        '; BEGIN; DROP TRIGGER ' +
        key +
        ' ON public.partrevision; DROP FUNCTION public.' +
        key +
        '(); COMMIT;',
    );
    sql('\\echo EXTENSION_REMOVED');
    child.stdin.end();
  };
  async function deliver(msg) {
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + eventToken, 'Content-Type': 'application/json' },
      body: JSON.stringify(msg),
      signal: AbortSignal.timeout(12000),
    });
    if (res.status !== 202) throw Error('HTTP ' + res.status);
    const { id, duplicate } = await res.json();
    console.log(
      JSON.stringify({
        received: new Date().toISOString(),
        part: msg.part,
        revision: msg.revision,
        id,
        duplicate,
      }),
    );
    return id;
  }
  let pending = Promise.resolve();
  function line(s) {
    if (s.includes('ERROR:')) console.error(s.slice(0, 210));
    if (s.includes('BRIDGE_READY')) console.log('BRIDGE_READY ' + space);
    if (s.includes('EXTENSION_REMOVED')) console.log('EXTENSION_REMOVED ' + key);
    if (!s.includes('part.released') || !s.includes(key)) return;
    const event = JSON.parse(s.slice(s.indexOf('{'), s.lastIndexOf('}') + 1));
    pending = pending
      .then(async () => {
        if (event.workspace !== space) return;
        if (demo && event.part === 'NA-250') {
          console.log('SIMULATED_LOSS NA-250');
          return;
        }
        const first = await deliver(event);
        if (demo && event.part === 'NA-100') {
          if (first !== (await deliver(event))) throw Error('Duplicate was not recognized');
        }
      })
      .catch((e) => {
        process.exitCode = 1;
        console.error('Delivery not acknowledged:', e.message);
      });
  }
  for (const stream of [child.stdout, child.stderr]) createInterface({ input: stream }).on('line', line);
  sql(
    "BEGIN; DO $$ BEGIN IF current_database() <> 'docdokuplm' OR current_user <> 'plm_r1' THEN RAISE EXCEPTION 'Wrong stand'; END IF; END $$;",
  );
  sql(
    'CREATE FUNCTION public.' +
      key +
      "() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN PERFORM pg_notify('" +
      key +
      "',json_build_object('kind','part.released','workspace',NEW.workspace_id,'part',NEW.partmaster_partnumber,'revision',NEW.version,'releaseDate',NEW.release_date)::text); RETURN NEW; END $$;",
  );
  sql(
    'CREATE TRIGGER ' +
      key +
      ' AFTER UPDATE OF release_date ON public.partrevision FOR EACH ROW WHEN (OLD.release_date IS NULL AND NEW.release_date IS NOT NULL AND NEW.workspace_id = ' +
      "'" +
      space +
      "') EXECUTE FUNCTION public." +
      key +
      '(); COMMIT;',
  );
  sql('LISTEN ' + key + ';');
  sql('\\echo BRIDGE_READY');
  // Hand the finite SQL script to WSL at once. The Windows pipe may buffer small writes.
  const seconds = Number(process.env.RELAY_SECONDS || (demo ? 75 : 3600));
  for (let n = 0; n < seconds; n++) sql('SELECT pg_sleep(1);');
  close();
  const exit = await done;
  await pending;
  if (exit) throw Error('psql exit ' + exit + '; inspect test trigger ' + key);
}
main().catch((err) => {
  console.error(err.message.slice(-120));
  process.exitCode = 1;
  db.$disconnect();
});
