// K9, K11. Use a disposable site after verify_event.py. Restore leaves B.1 WITHDRAWN.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('playwright-core');
const home = process.env.CH4_DIR;
const { site, slug, account } = JSON.parse(fs.readFileSync(path.join(home, 'client.json')));
const host = 'http://localhost:3101';
const api = 'http://127.0.0.1:3100/engineering/public/' + slug;
const out = path.join(home, 'browser');
fs.mkdirSync(out, { recursive: true });
async function readVersion(version, flow) {
  const result = await fetch(api + '/catalog');
  assert.equal(result.status, 200);
  const card = (await result.json()).items.find((x) => x.code === 'NA-100');
  assert.equal(card.version, version);
  assert.equal(card.attributes.find((x) => x.name === 'Подача').value, flow);
  const files = {};
  for (const item of card.files) {
    const r = await fetch('http://127.0.0.1:3100' + item.url);
    assert.equal(r.status, 200);
    const hash = require('node:crypto')
      .createHash('sha256')
      .update(Buffer.from(await r.arrayBuffer()))
      .digest('hex');
    assert.equal(item.sha256, hash);
    files[item.role] = hash;
  }
  return { version, flow, files };
}
async function run() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const p = await browser.newPage({ locale: 'ru-RU', viewport: { width: 1330, height: 960 } });
  try {
    p.setDefaultTimeout(10000);
    await p.goto(host + '/login?callbackUrl=/sites');
    await p.fill('#email', account.email);
    await p.fill('#password', account.password);
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(host + '/sites');
    await p.goto(host + '/sites/' + site + '/engineering');
    const button = (name) => p.getByRole('button', { name, exact: true });
    const before = await readVersion('A.1', '100');
    const publish = button('Утвердить и опубликовать B.1');
    await publish.waitFor();
    assert.equal(await p.locator('tr[data-changed="true"]').count(), 1);
    assert.match(await p.locator('tr[data-changed="true"]').innerText(), /100 м³\/ч.*105 м³\/ч/s);
    assert.equal(await p.getByText('Заменён', { exact: true }).count(), 1);
    assert.equal(await p.getByText('Без изменений', { exact: true }).count(), 3);
    await p.screenshot({ path: path.join(out, 'comparison.png'), fullPage: true });
    await publish.click();
    await p.getByText('Редакция B.1 опубликована на сайте.', { exact: true }).waitFor();
    const after = await readVersion('B.1', '105');
    assert.deepEqual(
      Object.keys(before.files).filter((k) => before.files[k] !== after.files[k]),
      ['passport'],
    );
    await button('A.1').click();
    await button('Восстановить A.1').click();
    await p.getByText('Редакция A.1 опубликована на сайте.', { exact: true }).waitFor();
    const restored = await readVersion('A.1', '100');
    assert.deepEqual(before, restored);
    fs.writeFileSync(
      path.join(out, 'review.json'),
      JSON.stringify({ at: new Date(), before, after, restored }, null, 2),
    );
    console.log('OK A.1 -> B.1 -> A.1 in Chrome with guest SHA-256 checks');
  } catch (e) {
    await p.screenshot({ path: path.join(out, 'review-error.png'), fullPage: true }).catch(() => {});
    throw e;
  } finally {
    await browser.close();
  }
}
run().catch((e) => {
  console.error(e.message.slice(0, 420));
  process.exitCode = 1;
});
