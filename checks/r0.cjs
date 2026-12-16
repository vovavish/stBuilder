const lz = require('../st_builder_frontend_next/node_modules/lzutf8');
const {chromium} = require('playwright-core');
const assert = require('node:assert/strict');
const {randomBytes} = require('node:crypto');
const {mkdirSync,writeFileSync} = require('node:fs');
const {join} = require('node:path');
const out = join(__dirname, '..', 'evidence-local');
const base = 'http://localhost:3001';
const api = 'http://127.0.0.1:3000';
const site = 'r0-' + randomBytes(4).toString('hex');
const slug = process.env.R0_ROOT ? '' : 'pumps';
const url = 'http://' + site + '.localhost:3001/' + slug;
const publishedApi = api + '/pages/getPublishedPage/' + site + '/' + slug;
const result = {started:new Date().toISOString(),url,checks:[]};
function pass(step, detail = true) {
  result.checks.push({step,detail});
  console.log('OK',step,detail);
}
async function run() {
  mkdirSync(out,{recursive:true});
  const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || 'chrome',headless:true});
  result.chrome = browser.version();
  const user = await browser.newContext({viewport:{width:1440,height:900}, locale:'ru-RU'});
  const guest = await browser.newContext({viewport:{width:1366,height:768}, locale:'ru-RU'});
  const watch = page => {
    page.setDefaultTimeout(25000);
    page.on('pageerror', e => console.log('Page error',e.message.slice(0,350)));
    page.on('response',res => { if(res.status()>=400) console.log('HTTP',res.status(),new URL(res.url()).pathname); });
  };
  user.on('page',watch); guest.on('page',watch);
  const p = await user.newPage();
  let last=p;
  const snap = (page,name)=>page.screenshot({path:join(out,site+'-'+name+'.png')});
  const click = (page,text)=>page.getByText(text,{exact:true}).first().click();
  const checkGuest = async (expected,absent) => {
    const q = await guest.newPage();
    last=q;
    const res = await q.goto(url,{waitUntil:'domcontentloaded'});
    assert.equal(res.status(),200);
    await q.getByText(expected,{exact:true}).first().waitFor();
    assert.equal((await q.locator('body').innerText()).includes(absent),false);
    assert(!(await guest.cookies()).some(c=>c.name.includes('session-token')));
    await snap(q,expected.endsWith('2') ? 'published-2':'published-1');
    await q.close();
  };
  try {
    await p.goto(base+'/register?callbackUrl=/sites');
    await p.locator('#email').fill(site+'@example.invalid');
    await p.locator('#password').fill(randomBytes(18).toString('hex'));
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(base+'/sites');
    await click(p,'Создать новый сайт');
    pass('Регистрация и вход через NextAuth');
    await p.getByPlaceholder('Мой новый сайт').fill('Насосные агрегаты');
    await p.getByPlaceholder('my-site',{exact:true}).fill(site);
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(base+'/sites');
    await click(p,'Редактировать сайт');
    await p.waitForURL(/sites\/settings\/\d+$/);
    pass('Создание сайта',p.url().split('/').pop());
    await click(p,'Создать новую страницу');
    await p.locator('#page_name').fill('Каталог насосов');
    if (slug) await p.locator('#page_slug').fill(slug);
    await p.getByText('Название заголовка',{exact:true}).first().waitFor();
    await snap(p,'template');
    await p.locator('form button[type=submit]').click();
    await p.waitForURL(/sites\/settings\/\d+$/);
    await p.getByText('Каталог насосов',{exact:true}).waitFor();
    await snap(p,'site');
    const opened = user.waitForEvent('page');
    await click(p,'Редактировать');
    const e = await opened;
    last=e;
    await e.waitForURL(/sites\/edit\/\d+$/);
    const pageId=e.url().split('/').pop();
    pass('Создание страницы и открытие редактора',pageId);
    const first='Насосный агрегат NA-100 · Редакция 1';
    const second='Насосный агрегат NA-100 · Редакция 2';
    const edit = async (before,after) => {
      last=e;
      const title=e.locator('[data-slate-editor]').first();
      await e.getByText(before,{exact:true}).first().waitFor();
      await title.click(); await title.click();
      await e.locator('[data-slate-editor][contenteditable=true]').first().waitFor();
      await title.click();
      await e.keyboard.press('Control+a');
      const saved=e.waitForResponse(r=>r.request().method()==='PATCH' && r.url().endsWith('/pages/updatePage/'+pageId) && r.ok()
        && lz.decompress(lz.decodeBase64(r.request().postDataJSON().page_data)).includes(after));
      await e.keyboard.type(after,{delay:35});
      await e.getByText(after,{exact:true}).first().waitFor();
      console.log('Текст введён',await title.innerText());
      await saved;
      console.log('Сервер сохранил текст');
      await e.reload();
      await e.getByText(after,{exact:true}).first().waitFor();
      await snap(e,'editor-'+after.slice(-1));
      pass('Craft.js, автосохранение и повторное открытие',after);
    };
    const publish = async () => {
      last=e;
      await click(e,'Опубликовать');
      await e.getByText('Опубликовать',{exact:true}).last().click();
      await e.getByText('Страница опубликована!',{exact:true}).waitFor();
      const link=await e.locator('a[href*=".localhost:"]').first().getAttribute('href');
      assert.equal(link,url);
      await snap(e,'dialog');
      await click(e,'Закрыть');
    };
    await edit('Название заголовка',first);
    assert.equal((await guest.request.get(publishedApi)).status(),404);
    assert.equal((await guest.request.get(api+'/pages/getPage/'+pageId)).status(),401);
    pass('До публикации гость получает 404 на публикацию и 401 на черновик');
    await publish();
    await checkGuest(first,second);
    pass('Публикация и открытие ссылки в отдельной сессии без входа');
    await edit(first,second);
    await checkGuest(first,second);
    pass('Сохранённый черновик не меняет опубликованную версию');
    await publish();
    await checkGuest(second,first);
    pass('Повторная публикация обновляет страницу');
    result.finished=new Date().toISOString();
    writeFileSync(join(out,site+'.json'),JSON.stringify(result,null,2));
  } catch(err) {
    if(!last.isClosed()){
      console.error('URL',last.url(),(await last.locator('body').innerText({timeout:3000}).catch(()=>'' )).slice(0,750));
      await snap(last,'failed').catch(()=>{});
    }
    throw err;
  } finally {await browser.close();}
}
run().catch(e=>{console.error(e.message);process.exitCode=1;});
