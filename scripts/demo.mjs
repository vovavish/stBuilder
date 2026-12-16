// Local example only. No access data are stored in the repository.
import { readFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { spawnSync, spawn } from 'node:child_process';
import { setTimeout as wait } from 'node:timers/promises';
import { createConnection } from 'node:net';

const home = resolve(process.env.CH4_DIR || '.local/demo');
const lab = resolve(process.env.LAB_PATH || '.');
const cfg = JSON.parse(readFileSync(join(home, 'client.json'), 'utf8'));
const config = join(home, 'comparison.json');
const preview = existsSync(config) && JSON.parse(readFileSync(config, 'utf8'));
const check = process.argv.includes('--check');
if (process.argv.includes('--login')) {
  console.log('Только для локального стенда. Скройте окно перед показом.');
  console.log('Почта     ' + cfg.account.email + '\nПароль    ' + cfg.account.password);
  process.exit(0);
}
const env = { ...process.env, API_LOCAL_PORT: '3100', WEB_LOCAL_PORT: '3101', PG_LOCAL_PORT: '55434' };
const endpoint = 'http://127.0.0.1:3100/engineering/public/' + cfg.slug;
const url = 'http://' + cfg.slug + '.localhost:3101/';
const listening = (port) =>
  new Promise((resolve) => {
    const socket = createConnection({ port, host: '127.0.0.1' });
    const close = (up) => {
      socket.destroy();
      resolve(up);
    };
    socket.once('connect', () => close(true));
    socket.once('error', () => close(false));
    socket.setTimeout(1500, () => close(false));
  });
async function probe(url, headers = {}) {
  try {
    return (await fetch(url, { headers, signal: AbortSignal.timeout(3200) })).ok;
  } catch {
    return false;
  }
}
const wsl = ['-d', 'stBuilder-DocDoku-R1', '--exec'];
function docker(...args) {
  return (
    spawnSync('wsl.exe', [...wsl, ...args], { stdio: 'ignore', windowsHide: true, timeout: 20000 })
      .status === 0
  );
}
async function sources() {
  if ((await listening(18001)) && (await listening(18002))) return;
  console.log('Запускаю локальные контейнеры источников. Загрузка PDM может занять несколько минут.');
  if (!docker('docker', 'info')) {
    const worker = spawn(
      'wsl.exe',
      [
        ...wsl,
        'dockerd',
        '--host=unix:///var/run/docker.sock',
        '--storage-driver=overlay2',
        '--log-level=warn',
      ],
      { stdio: 'ignore', windowsHide: true, detached: true },
    );
    worker.on('error', () => console.log('WSL недоступна.'));
    worker.unref();
    let ok = false;
    for (let n = 0; n < 24 && !ok; n++) {
      await wait(1000);
      ok = docker('docker', 'info');
    }
    if (!ok) {
      console.log('Источники недоступны. Сохранённые публикации продолжат работать.');
      return;
    }
  }
  for (const dir of ['/opt/plm-r1', '/opt/erp-vkr']) {
    if (!docker('sh', '-c', 'cd ' + dir + ' && docker compose start'))
      console.log('Проверьте контейнеры ' + dir);
  }
}
if (!check && process.argv.includes('--sources')) await sources();
console.log('\nКаталог      ' + url + '\nКарточка     ' + url + 'na-100');
console.log('Вход         http://localhost:3101/login?callbackUrl=/sites');
console.log('Управление   http://localhost:3101/sites/' + cfg.site + '/engineering');
if (preview) console.log('Сравнение    http://localhost:3101/sites/' + preview.site + '/engineering');
const [api, web] = await Promise.all([listening(3100), listening(3101)]);
if (!check && !(api && web)) {
  if (
    !existsSync(join(lab, '.local', 'secrets.json')) ||
    !existsSync(join(lab, '.local', 'postgres', 'PG_VERSION'))
  ) {
    throw Error('Нет подготовленной базы демонстрации. Проверьте LAB_PATH.');
  }
  const mode = api ? 'web' : web ? 'api' : 'start';
  console.log('Запуск ' + mode + '. Оставьте это окно открытым.');
  const status = spawnSync(process.execPath, ['scripts/local.mjs', mode], {
    cwd: lab,
    env,
    stdio: 'inherit',
  });
  process.exit(status.status ?? 1);
}
const results = await Promise.all([
  probe(endpoint + '/catalog'),
  probe('http://localhost:3101/login'),
  probe('http://127.0.0.1:18001/docdoku-plm-server-rest/api/auth/providers'),
  probe('http://127.0.0.1:18002/api/method/ping', { 'X-Frappe-Site-Name': 'vkr.local' }),
]);
for (const [i, name] of ['API каталога', 'Вход сотрудника', 'DocDokuPLM', 'ERPNext'].entries()) {
  console.log(name.padEnd(22) + (results[i] ? 'доступен' : 'нет ответа'));
}
if (!results[0] || !results[1]) process.exitCode = 1;
