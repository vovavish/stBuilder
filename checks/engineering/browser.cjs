const fs = require('node:fs'),
  path = require('node:path'),
  assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const lz = require('../../st_builder_frontend_next/node_modules/lzutf8');
const home = process.env.CH4_DIR;
const settings = JSON.parse(fs.readFileSync(path.join(home, 'client.json')));
const { account, site, slug } = settings;
const root = 'http://localhost:3101',
  address = 'http://' + slug + '.localhost:3101/';
const out = path.join(home, 'browser');
fs.mkdirSync(out, { recursive: true });
const checks = [];
const ok = (step, detail = true) => {
  checks.push({ step, detail });
  console.log('OK', step, detail);
};
const click = (page, name) => page.getByText(name, { exact: true }).first().click();
const shot = async (p, name) =>
  p.screenshot({ path: path.join(out, name + '.png'), fullPage: true, timeout: 25000 });
async function test() {
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: true,
    args: ['--enable-unsafe-swiftshader'],
  });
  const staff = await browser.newContext({ locale: 'ru-RU', viewport: { width: 1450, height: 980 } });
  const guest = await browser.newContext({ locale: 'ru-RU', viewport: { width: 1420, height: 950 } });
  let last;
  function watch(p) {
    last = p;
    p.setDefaultTimeout(27000);
    p.on('pageerror', (e) => console.log('PAGE', e.message.slice(0, 130)));
    p.on('response', (r) => {
      if (r.status() >= 400) console.log(r.status(), new URL(r.url()).pathname);
    });
  }
  staff.on('page', watch);
  guest.on('page', watch);
  try {
    const p = await staff.newPage();
    await p.goto(root + '/login?callbackUrl=/sites');
    await p.locator('#email').fill(account.email);
    await p.locator('#password').fill(account.password);
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(root + '/sites');
    ok('login');
    await p.goto(root + '/sites/settings/' + site);
    await p.getByText('Инженерный каталог', { exact: false }).first().click();
    await p.waitForURL(root + '/sites/' + site + '/engineering');
    await p.getByText('72 кг', { exact: true }).first().waitFor();
    await shot(p, 'staff');
    await click(p, 'Обновления');
    await p
      .getByText(/№ [0-9]+/)
      .first()
      .waitFor();
    await shot(p, 'jobs');
    await click(p, 'Подключения');
    await click(p, 'Показать изделия PDM');
    await p.getByText('NA-160', { exact: true }).first().waitFor();
    await shot(p, 'sources');
    ok('staff catalog, runs and PDM');
    await p.goto(root + '/sites/settings/' + site);
    await p.getByText('Создать новую страницу', { exact: true }).waitFor();
    if (!(await p.getByText('Насосное оборудование', { exact: true }).count())) {
      await click(p, 'Создать новую страницу');
      await p.locator('#page_name').fill('Насосное оборудование');
      await p.getByText('Название заголовка', { exact: true }).first().waitFor();
      await p.locator('form button[type=submit]').click();
      await p.waitForURL(root + '/sites/settings/' + site);
    }
    await p.getByText('Насосное оборудование', { exact: true }).waitFor();
    const opened = staff.waitForEvent('page');
    await click(p, 'Редактировать');
    const e = await opened;
    await e.waitForURL(/sites\/edit\/\d+/);
    const id = e.url().split('/').pop();
    await e.locator('[data-slate-editor]').first().waitFor();
    const save = (match) =>
      e.waitForResponse((r) => {
        if (r.request().method() !== 'PATCH' || !r.url().endsWith('/pages/updatePage/' + id) || !r.ok())
          return false;
        const data = lz.decompress(lz.decodeBase64(r.request().postDataJSON().page_data));
        return match(data);
      });
    if (await e.getByText('Название заголовка', { exact: true }).count()) {
      const title = e.locator('[data-slate-editor]').first();
      await title.click();
      await title.click();
      await e.locator('[data-slate-editor][contenteditable=true]').first().waitFor();
      await title.click();
      await e.keyboard.press('Control+a');
      const wait = save((s) => s.includes('Насосные агрегаты'));
      await e.keyboard.type('Насосные агрегаты', { delay: 30 });
      await wait;
    }
    if (await e.getByText('Добавьте текст в этот блок', { exact: true }).count()) {
      const description = e.getByText('Добавьте текст в этот блок', { exact: true }).first();
      await description.dblclick();
      await e.locator('[data-slate-editor][contenteditable=true]').first().waitFor();
      await description.click();
      await e.keyboard.press('Control+a');
      const wait = save((s) => s.includes('Выберите агрегат'));
      await e.keyboard.type('Выберите агрегат, чтобы открыть модель, чертёж и паспорт.', { delay: 18 });
      await wait;
    }
    if (!(await e.getByText('Все опубликованные изделия сайта', { exact: true }).count())) {
      await click(e, 'Открыть');
      const wait = save((s) => s.includes('EngineeringBlock'));
      await click(e, 'Каталог изделий');
      await wait;
      await click(e, 'Скрыть');
    }
    await e.reload();
    await e.getByText('Все опубликованные изделия сайта', { exact: true }).waitFor();
    await e.getByText('Насосные агрегаты', { exact: true }).first().waitFor();
    await e.getByText('Насосный агрегат NA-100', { exact: true }).first().waitFor();
    await shot(e, 'editor');
    ok('Craft reload: legacy title and linked catalog', id);
    await click(e, 'Опубликовать');
    await e.getByText('Опубликовать', { exact: true }).last().click();
    await e.getByText('Страница опубликована!', { exact: true }).waitFor();
    const link = await e.locator('a[href*=".localhost:"]').first().getAttribute('href');
    assert.equal(link, address);
    ok('publish', link);
    const g = await guest.newPage();
    await g.goto(link);
    await g.getByText('Насосный агрегат NA-250', { exact: true }).first().waitFor();
    await g.waitForTimeout(500);
    await shot(g, 'catalog');
    await click(g, 'Насосный агрегат NA-100');
    const canvas = g.locator('canvas[data-mm]').first();
    await canvas.waitFor();
    assert.equal(await canvas.getAttribute('data-mm'), '770.0,320.0,390.0');
    await g.getByText('Оставить заявку', { exact: true }).first().waitFor();
    const rect = await canvas.boundingBox();
    await g.waitForTimeout(300);
    await g.mouse.move(1, 1);
    const before = await canvas.screenshot();
    await g.mouse.move(rect.x + rect.width * 0.42, rect.y + rect.height * 0.43);
    await g.mouse.down();
    await g.mouse.move(rect.x + rect.width * 0.7, rect.y + rect.height * 0.6, { steps: 12 });
    await g.mouse.up();
    const turned = await canvas.screenshot();
    assert(!before.equals(turned));
    await g.getByRole('button', { name: 'Увеличить', exact: true }).click();
    await g.mouse.move(1, 1);
    assert(!turned.equals(await canvas.screenshot()));
    await g.getByRole('button', { name: 'Вернуть исходный вид' }).click();
    await g.mouse.move(1, 1);
    await g.waitForTimeout(200);
    const reset = await canvas.screenshot();
    assert(reset.equals(before), 'reset render');
    await shot(g, 'product');
    ok('model, dimension, orbit, zoom and reset');
    await g.getByRole('button', { name: 'Чертёж DXF' }).click();
    assert.equal(
      await g
        .locator('svg[aria-label="Габаритный чертёж"] line')
        .first()
        .waitFor({ state: 'attached' })
        .then(() => g.locator('svg[aria-label="Габаритный чертёж"] line').count()),
      95,
    );
    await shot(g, 'drawing');
    await g.getByRole('button', { name: 'Паспорт PDF' }).click();
    const pdf = g.locator('iframe[title="Паспорт изделия"]');
    await pdf.waitFor();
    const file = await guest.request.get(await pdf.getAttribute('src'));
    assert((await file.body()).toString('ascii', 0, 5) === '%PDF-');
    ok('DXF and PDF');
    const mobile = await browser.newContext({ viewport: { width: 390, height: 840 }, locale: 'ru-RU' });
    mobile.on('page', watch);
    await mobile.addInitScript(() => {
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type, ...args) {
        return type === 'webgl2' ? null : get.call(this, type, ...args);
      };
    });
    const m = await mobile.newPage();
    await m.goto(link);
    await click(m, 'Насосный агрегат NA-100');
    await m.getByText(/WebGL 2 недоступен/).waitFor();
    await m.getByText('Характеристики', { exact: true }).waitFor();
    assert(await m.getByRole('link', { name: 'Паспорт PDF' }).isVisible());
    assert(await m.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
    assert(!(await m.getByText(/Вращение мышью/).isVisible()));
    await shot(m, 'mobile');
    ok('mobile without WebGL 2');
    assert(!(await guest.cookies()).some((c) => c.name.includes('session-token')));
    fs.writeFileSync(
      path.join(out, 'browser.json'),
      JSON.stringify({ at: new Date(), chrome: browser.version(), checks }, null, 2),
    );
  } catch (e) {
    console.log('at', last?.url()?.split('?')[0]);
    if (last) await shot(last, 'error').catch(() => {});
    throw e;
  } finally {
    await browser.close();
  }
}
test().catch((e) => {
  console.error(e.message.slice(0, 540));
  process.exitCode = 1;
});
