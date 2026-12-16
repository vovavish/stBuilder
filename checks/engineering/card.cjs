// K10: two independent Craft pages must resolve one published revision.
const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const lz = require('../../st_builder_frontend_next/node_modules/lzutf8');
const home = process.env.CH4_DIR;
const { site, slug, account } = JSON.parse(fs.readFileSync(path.join(home, 'client.json')));
const api = 'http://127.0.0.1:3100',
  root = 'http://localhost:3101',
  pub = 'http://' + slug + '.localhost:3101';
const out = path.join(home, 'browser');
async function start() {
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: true,
    args: ['--enable-unsafe-swiftshader'],
  });
  const p = await browser.newPage({ viewport: { width: 1440, height: 980 } });
  const g = await browser.newPage({ viewport: { width: 1220, height: 880 } });
  try {
    await p.goto(root + '/login?callbackUrl=/sites');
    await p.fill('#email', account.email);
    await p.fill('#password', account.password);
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(root + '/sites');
    const login = await fetch(api + '/auth/local/signin', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(account),
    });
    const headers = {
      'Content-Type': 'application/json',
      Authorization: 'Bearer ' + (await login.json()).access_token,
    };
    const catalog = async () =>
      (await (await fetch(api + '/engineering/public/' + slug + '/catalog')).json()).items;
    const cards = await catalog(),
      pump = cards.find((c) => c.code === 'NA-100');
    const pages = await (await fetch(api + '/pages/getPages/' + site, { headers })).json();
    let page = pages.find((a) => a.page_slug === 'na-100');
    if (!page) {
      const template = JSON.parse(
        lz.decompress(lz.decodeBase64(pages.find((a) => !a.page_slug).page_data)),
      );
      const body = {
        page_name: 'Техническая карточка NA-100',
        page_slug: 'na-100',
        page_data: lz.encodeBase64(
          lz.compress(JSON.stringify({ ROOT: { ...template.ROOT, nodes: [] } })),
        ),
      };
      page = await (
        await fetch(api + '/pages/create/' + site, {
          method: 'POST',
          headers,
          body: JSON.stringify(body),
        })
      ).json();
    }
    assert(page.id);
    await p.goto(root + '/sites/edit/' + page.id);
    const click = (name) => p.getByText(name, { exact: true }).first().click();
    await p.getByText('Открыть', { exact: true }).waitFor();
    const field = p.getByLabel('Выберите изделие', { exact: true });
    if (!(await field.count())) {
      await click('Открыть');
      await click('Карточка изделия');
      await click('Скрыть');
    }
    await field.waitFor();
    if ((await field.inputValue()) !== String(pump.productId)) {
      const save = p.waitForResponse(
        (r) =>
          r.request().method() === 'PATCH' &&
          r.ok() &&
          r.url().endsWith('/updatePage/' + page.id) &&
          lz
            .decompress(lz.decodeBase64(r.request().postDataJSON().page_data))
            .includes('"productId":' + pump.productId),
      );
      await field.selectOption({ label: 'NA-100' });
      await save;
    }
    await p.reload();
    await p.getByText('Насосный агрегат NA-100', { exact: true }).first().waitFor();
    assert.equal(await field.inputValue(), String(pump.productId));
    await click('Опубликовать');
    await p.getByText('Опубликовать', { exact: true }).last().click();
    await p.getByText('Страница опубликована!', { exact: true }).waitFor();
    await g.goto(pub + '/na-100');
    await g.getByText('Насосный агрегат NA-100', { exact: true }).waitFor();
    await g.getByText('Выпуск ' + pump.version, { exact: true }).waitFor();
    await g.locator('canvas[data-mm]').waitFor();
    const file = await g.getByRole('link', { name: 'Паспорт PDF' }).getAttribute('href');
    assert.equal(file, api + pump.files.find((f) => f.role === 'passport').url);
    assert.deepEqual(await catalog(), cards);
    await g.screenshot({ path: path.join(out, 'card.png'), fullPage: true });
    const report = {
      at: new Date(),
      page: page.id,
      revision: pump.revisionId,
      version: pump.version,
      product: pump.productId,
      sameCatalog: true,
      samePassport: true,
      address: pub + '/na-100',
    };
    console.log(JSON.stringify(report));
    fs.writeFileSync(path.join(out, 'card.json'), JSON.stringify(report, null, 2));
  } catch (err) {
    console.log(p.url().split('?')[0]);
    await p.screenshot({ path: path.join(out, 'card-error.png') });
    throw err;
  } finally {
    await browser.close();
  }
}
start().catch((e) => {
  console.error(e.message.slice(0, 370));
  process.exitCode = 1;
});
