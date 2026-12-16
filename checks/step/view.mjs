import {chromium} from 'playwright-core';
import {build} from 'esbuild';
import {readFileSync,writeFileSync} from 'node:fs';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {dirname,resolve} from 'node:path';
import assert from 'node:assert/strict';
process.chdir(dirname(fileURLToPath(import.meta.url)));
const metrics=JSON.parse(readFileSync('generated/metrics.json'));
const pumps=Object.fromEntries(metrics.models.map(m=>[m.file.slice(0,-4),{glb:readFileSync('generated/'+m.file).toString('base64'),mm:m.expectedMm}]));
async function bundle(src){return (await build({entryPoints:[src],bundle:true,minify:true,write:false,format:'iife',legalComments:'inline'})).outputFiles[0].text}
const three=await bundle('viewer.js');
const babylon=await bundle('babylon.js');
const html=`<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Насосные агрегаты · Проверка STEP → GLB</title>
<style>*{box-sizing:border-box}body{margin:0;font:15px system-ui;background:#edf2f5;color:#132f40;display:flex;flex-direction:column;height:100dvh}header,footer,nav{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}header,footer{padding:18px 4vw}header{background:#fff;border-bottom:1px solid #d7e0e4}footer{border-top:1px solid #d7e0e4;font-size:14px;color:#3a5566}h1{font-size:clamp(17px,2vw,23px);margin:0;letter-spacing:-.03em}small{display:block;margin-top:5px;color:#476171}button{cursor:pointer;font:600 14px system-ui;color:#1b465d;border:1px solid #b6c9d1;padding:10px 16px;border-radius:7px;background:white}button[aria-pressed=true]{background:#125c68;color:white;border-color:#125c68}button:hover{border-color:#125c68}canvas{display:block;width:100%;flex:1;min-height:0;touch-action:none}strong{font-variant-numeric:tabular-nums;color:#173a4b}</style>
<header><div><h1>Насосные агрегаты</h1><small>Контрольные модели · STEP → GLB</small></div><nav></nav><button id="reset">Сбросить вид</button></header>
<canvas></canvas><footer><strong id="size"></strong><span>Вращайте модель мышью · Масштабируйте колесом</span></footer>
<script>window.pumpData=${JSON.stringify(pumps)};</script><script>${three.replaceAll('</script','<\\/script')}</script></html>`;
writeFileSync('generated/pumps.html',html);
const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome',args:['--enable-unsafe-swiftshader']});
const results=[];
try{
  const page=await browser.newPage({viewport:{width:1120,height:720}});
  page.on('pageerror',e=>console.error(e.message.slice(0,320)));
  await page.goto(pathToFileURL(resolve('generated/pumps.html')).href);
  for(const engine of ['Three','Babylon'])for(const [code,sample] of Object.entries(pumps)){
    if(engine==='Three'){
      await page.locator('[data-code="'+code+'"]').click();
      await page.waitForFunction(c=>window.result?.code===c,code,{timeout:18000});
    }else{
      await page.goto('about:blank');
      await page.setContent('<body style="margin:0"><canvas width="1120" height="720"></canvas></body>');
      await page.evaluate(s=>window.sample=s,sample);
      await page.addScriptTag({content:babylon});
      await page.waitForFunction(()=>window.result?.triangles>0,undefined,{timeout:18000});
    }
    const result=await page.evaluate(()=>window.result);
    const ref=metrics.models.find(m=>m.file===code+'.glb');
    assert.equal(result.triangles,ref.triangles);
    assert(result.mm.every((n,i)=>Math.abs(n-ref.expectedMm[i])<=metrics.config.toleranceMm));
    const snap=()=>page.screenshot({path:'generated/'+code+'-'+engine+'.png'});
    const before=await snap();
    if(engine==='Three' && code==='NA-100'){
      await page.mouse.move(480,340);await page.mouse.down();await page.mouse.move(700,380,{steps:8});await page.mouse.up();
      assert(!before.equals(await page.screenshot()));
      await page.locator('#reset').click();
      await page.mouse.move(500,350);await page.mouse.wheel(0,-110);await page.waitForTimeout(180);
      assert(!before.equals(await page.screenshot()));
      await page.locator('#reset').click();
    }
    results.push({engine,code,...result});console.log(engine,code,result.triangles);
  }
  writeFileSync('generated/viewers.json',JSON.stringify({chrome:browser.version(),results},null,2)+'\n');
}finally{await browser.close()}
