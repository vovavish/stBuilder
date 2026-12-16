import { randomBytes } from 'node:crypto';
import { spawn, spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const local = join(root, '.local');
const data = join(local, 'postgres');
const backend = join(root, 'st_builder_backend');
const frontend = join(root, 'st_builder_frontend_next');
const port = process.env.PG_LOCAL_PORT || '55432';
const host = '127.0.0.1';
const apiPort = process.env.API_LOCAL_PORT || '3000',
  webPort = process.env.WEB_LOCAL_PORT || '3001';
const origin = 'http://localhost:' + webPort;
const action = process.argv[2] || 'start';
const pg = (name) => join(process.env.PG_BIN || '', name + (process.platform === 'win32' ? '.exe' : ''));
const key = () => randomBytes(32).toString('hex');
const settings = join(local, 'secrets.json');
function run(file, args, cwd = root, opts = {}) {
  const result = spawnSync(file, args, { cwd, stdio: 'inherit', ...opts });
  if (result.error) throw result.error;
  if (result.status !== 0) throw Error(file + ' exited with ' + result.status);
}
function running() {
  const r = spawnSync(pg('pg_ctl'), ['status', '-D', data], { stdio: 'ignore' });
  if (r.error) throw r.error;
  return r.status === 0;
}
function stopDb() {
  if (existsSync(join(data, 'PG_VERSION')) && running())
    run(pg('pg_ctl'), ['stop', '-D', data, '-m', 'fast', '-w']);
}
if (action === 'stop-db') {
  stopDb();
  process.exit(0);
}
if (!['db', 'setup', 'start', 'dev', 'build', 'api', 'web'].includes(action))
  throw Error('Use db, setup, build, dev, start or stop-db');
mkdirSync(local, { recursive: true, mode: 0o700 });
if (!existsSync(settings)) {
  if (existsSync(join(data, 'PG_VERSION'))) throw Error('Missing local secrets for existing cluster');
  writeFileSync(settings, JSON.stringify({ db: key(), access: key(), refresh: key(), session: key() }), {
    flag: 'wx',
    mode: 0o600,
  });
}
const secrets = JSON.parse(readFileSync(settings, 'utf8'));
if (!existsSync(join(data, 'PG_VERSION'))) {
  const pw = join(local, 'init-password');
  const { unlinkSync } = await import('node:fs');
  writeFileSync(pw, secrets.db + '\n', { flag: 'wx', mode: 0o600 });
  try {
    run(pg('initdb'), [
      '-D',
      data,
      '-U',
      'st_local',
      '-E',
      'UTF8',
      '--locale=C',
      '--auth=scram-sha-256',
      '--pwfile=' + pw,
    ]);
  } finally {
    unlinkSync(pw);
  }
}
if (!running())
  run(
    pg('pg_ctl'),
    ['start', '-D', data, '-l', join(local, 'postgres.log'), '-o', '-h ' + host + ' -p ' + port, '-w'],
    root,
    { stdio: 'ignore' },
  );
const conn = ['-h', host, '-p', port, '-U', 'st_local'];
const pgEnv = { ...process.env, PGPASSWORD: secrets.db };
const test = spawnSync(
  pg('psql'),
  [
    ...conn,
    '-X',
    '-w',
    '-d',
    'postgres',
    '-Atc',
    "select 1 from pg_database where datname='st_builder_r0'",
  ],
  { encoding: 'utf8', env: pgEnv },
);
if (test.status !== 0) throw Error(test.stderr || 'Cannot connect to isolated cluster');
if (test.stdout.trim() !== '1')
  run(pg('createdb'), [...conn, '-w', 'st_builder_r0'], root, { env: pgEnv });
console.log('PostgreSQL ready on ' + host + ':' + port + ' / st_builder_r0');
if (action === 'db') process.exit(0);
const apiEnv = {
  ...process.env,
  ENGINEERING_STORE: join(local, 'engineering'),
  HOST: host,
  PORT: apiPort,
  FRONTEND_URL: origin,
  DATABASE_URL:
    'postgresql://st_local:' + secrets.db + '@' + host + ':' + port + '/st_builder_r0?schema=public',
  JWT_SECRET: secrets.access,
  JWT_REFRESH_SECRET: secrets.refresh,
  JWT_EXPIRES_IN: '1h',
  JWT_REFRESH_EXPIRES_IN: '7d',
};
const webEnv = {
  ...process.env,
  NEXT_TELEMETRY_DISABLED: '1',
  NEXTAUTH_SECRET: secrets.session,
  NEXTAUTH_URL: origin,
  NEXT_PUBLIC_API_URL: 'http://127.0.0.1:' + apiPort,
  NEXT_PUBLIC_SITE_DOMAIN: 'localhost:' + webPort,
};
const node = process.execPath;
const prisma = 'node_modules/prisma/build/index.js';
const next = 'node_modules/next/dist/bin/next';
if (action === 'setup') {
  for (const args of [
    ['generate'],
    ['migrate', 'deploy'],
    ['migrate', 'status'],
    [
      'migrate',
      'diff',
      '--from-schema-datasource',
      'prisma/schema.prisma',
      '--to-schema-datamodel',
      'prisma/schema.prisma',
      '--exit-code',
    ],
  ]) {
    run(node, [prisma, ...args], backend, { env: apiEnv });
  }
  run(node, ['node_modules/@nestjs/cli/bin/nest.js', 'build'], backend, { env: apiEnv });
  process.exit(0);
}
if (action === 'build') {
  run(node, [next, 'build'], frontend, { env: webEnv });
  process.exit(0);
}
if (action === 'web') {
  run(node, ['--dns-result-order=ipv4first', next, 'start', '-H', 'localhost', '-p', webPort], frontend, {
    env: webEnv,
  });
  process.exit(0);
}
if (action === 'api') {
  run(node, ['dist/main.js'], backend, { env: apiEnv });
  process.exit(0);
}
const api = spawn(node, ['dist/main.js'], { cwd: backend, env: apiEnv, stdio: 'inherit' });
// Next normalizes 127.0.0.1 to localhost inside middleware. Keep the rewrite same-origin.
const web = spawn(
  node,
  [
    '--dns-result-order=ipv4first',
    next,
    action === 'dev' ? 'dev' : 'start',
    '-H',
    'localhost',
    '-p',
    webPort,
  ],
  { cwd: frontend, env: webEnv, stdio: 'inherit' },
);
let stopping = false;
function stop(code) {
  if (stopping) return;
  stopping = true;
  for (const child of [api, web]) if (child.exitCode === null) child.kill();
  stopDb();
  process.exitCode = code;
}
for (const child of [api, web]) child.on('exit', (code) => stop(code ?? 1));
process.on('SIGINT', () => stop(0));
process.on('SIGTERM', () => stop(0));
