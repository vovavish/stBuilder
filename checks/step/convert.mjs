import {readFileSync,writeFileSync,renameSync,mkdirSync} from 'node:fs';
import {basename,join,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {Document,NodeIO} from '@gltf-transform/core';
import occtImport from 'occt-import-js';
import validator from 'gltf-validator';

const hash=data=>createHash('sha256').update(data).digest('hex');
const home=dirname(fileURLToPath(import.meta.url));
const configBytes=readFileSync(join(home,'config.json'));
const config=JSON.parse(configBytes);
const require=createRequire(import.meta.url);
const version=require('occt-import-js/package.json').version;
const input=process.argv[2], output=process.argv[3];
const start=performance.now();
function xyz(values,scale) {
  const result=new Float32Array(values.length);
  for(let i=0;i<values.length;i+=3){
    result[i]=values[i]*scale;
    result[i+1]=values[i+2]*scale;
    result[i+2]=-values[i+1]*scale;
  }
  if(!result.every(Number.isFinite)) throw Error('Invalid vertex');
  return result;
}
async function convert(){
  const raw=readFileSync(input);
  const sha256=hash(raw);
  if(!raw.subarray(0,128).toString().includes('ISO-10303-21;') ||
     !raw.subarray(-512).toString().includes('END-ISO-10303-21;'))
    throw Error('STEP_INCOMPLETE: отсутствует начало или конец файла STEP');
  const occt=await occtImport();
  const model=occt.ReadStepFile(new Uint8Array(raw), config.occt);
  if(!model.success || !model.meshes?.length) throw Error('STEP_NO_MESH: геометрия не прочитана');
  const doc=new Document(), buffer=doc.createBuffer(), scene=doc.createScene('Pump');
  doc.getRoot().setDefaultScene(scene);
  const info={source:basename(input),sha256,configSha256:hash(configBytes),occtImportJs:version};
  scene.setExtras(info);
  const materials=['#35495d','#237c93','#e29c44','#668391'].map((color,i)=>{
    const rgb=color.match(/[0-9a-f]{2}/gi).map(c=>Math.pow(parseInt(c,16)/255,2.2));
    return doc.createMaterial('group-'+i).setBaseColorFactor([...rgb,1]).setRoughnessFactor(0.55).setMetallicFactor(0.22);
  });
  const accessor=(type,arr)=>doc.createAccessor().setBuffer(buffer).setType(type).setArray(arr);
  let triangles=0;
  for(const [i,m] of model.meshes.entries()){
    const pos=xyz(m.attributes.position.array,0.001);
    const ind=new Uint32Array(m.index.array);
    if(!pos.length || !ind.length || ind.length%3 || ind.some(v=>v>=pos.length/3)) throw Error('Invalid mesh');
    const prim=doc.createPrimitive().setAttribute('POSITION',accessor('VEC3',pos))
      .setIndices(accessor('SCALAR',ind))
      .setMaterial(materials[i<3?0:i<10?1:i===10?2:3]);
    if (m.attributes.normal) prim.setAttribute('NORMAL',accessor('VEC3',xyz(m.attributes.normal.array,1)));
    const name='Body-'+(i+1);
    scene.addChild(doc.createNode(name).setMesh(doc.createMesh(name).addPrimitive(prim)));
    triangles+=ind.length/3;
  }
  const glb=await new NodeIO().writeBinary(doc);
  const convertMs=performance.now()-start;
  const report=await validator.validateBytes(glb,{maxIssues:5});
  const {numErrors,numWarnings,messages}=report.issues;
  if(numErrors) throw Error(JSON.stringify(messages));
  const digest=hash(glb);
  if(hash(readFileSync(input))!==sha256) throw Error('STEP changed during conversion');
  mkdirSync(output,{recursive:true});
  const file=basename(input).replace(/\.step$/i,'')+'.glb';
  const tmp=join(output,file+'.'+process.pid+'.tmp');
  writeFileSync(tmp,glb,{flag:'wx'});
  renameSync(tmp,join(output,file));
  console.log(JSON.stringify({...info,file,glbSha256:digest,meshes:model.meshes.length,triangles,
    bytes:glb.byteLength,convertMs:+convertMs.toFixed(2),maxRSSKiB:process.resourceUsage().maxRSS,
    validation:{numErrors,numWarnings,messages}}));
}
convert().catch(err=>{console.error(err.message);process.exitCode=1});
