import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {dirname,join} from 'node:path';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {NodeIO} from '@gltf-transform/core';
const dir=dirname(fileURLToPath(import.meta.url));
process.chdir(dir);
const hash=path=>createHash('sha256').update(readFileSync(path)).digest('hex');
const config=JSON.parse(readFileSync('config.json'));
const spec=JSON.parse(readFileSync('fixtures/dimensions.json'));
const results={utc:new Date().toISOString(),node:process.version,config,models:[]};
function run(input){
  return spawnSync(process.execPath,['convert.mjs',input,'generated'],{timeout:120000,encoding:'utf8'});
}
for (const ref of spec) {
  const path=join('fixtures',ref.code+'.step');
  assert.equal(hash(path),ref.sha256);
  const res=run(path);
  assert.equal(res.status,0,res.stderr||res.error?.message);
  const result=JSON.parse(res.stdout.trim().split('\n').pop());
  assert.equal(hash(path),ref.sha256);
  assert.equal(result.sha256,ref.sha256);
  const glb=join('generated',result.file);
  assert.equal(hash(glb),result.glbSha256);
  const doc=await new NodeIO().read(glb);
  const lo=[Infinity,Infinity,Infinity],hi=lo.map(x=>-x);
  for(const mesh of doc.getRoot().listMeshes())for(const p of mesh.listPrimitives()){
    const a=p.getAttribute('POSITION').getArray();
    for(let i=0;i<a.length;i++) { lo[i%3]=Math.min(lo[i%3],a[i]);hi[i%3]=Math.max(hi[i%3],a[i]); }
  }
  const mm=[0,2,1].map(i=>+(1000*(hi[i]-lo[i])).toFixed(6));
  const err=mm.map((x,i)=>+Math.abs(x-ref.xyz_mm[i]).toFixed(6));
  assert(Math.max(...err)<=config.toleranceMm);
  results.models.push({...result,expectedMm:ref.xyz_mm,actualMm:mm,absErrorMm:err});
  console.log(result.file,mm,err,result.triangles,result.convertMs,result.maxRSSKiB,result.validation.numWarnings);
}
mkdirSync('generated/negative',{recursive:true});
const bad='generated/negative/NA-100.step';
const before=hash('generated/NA-100.glb');
writeFileSync(bad,readFileSync('fixtures/NA-100.step').subarray(0,2700));
const failed=run(bad);
assert.equal(failed.status,1);
assert.match(failed.stderr,/STEP_INCOMPLETE/);
assert.equal(hash('generated/NA-100.glb'),before);
results.negative={case:'truncated STEP',error:failed.stderr.trim(),previousGlbUnchanged:true};
console.log(results.negative);
writeFileSync('generated/metrics.json',JSON.stringify(results,null,2)+'\n');
