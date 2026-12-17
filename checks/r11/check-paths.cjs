const assert = require('node:assert/strict');
const path = require('node:path');
const build = path.resolve(process.argv[2]);
const { DocDoku } = require(path.join(build,'sources'));
const { validate } = require(path.join(build,'contracts'));
const base = 'DEMO/parts/RN-0001/B/1/', file = 'RN-0001.step';
const fresh = base + 'attachedfiles/' + file;
function read(selected, duplicates=true, extra={}) {
  const cred = {space:'DEMO'};
  const p = new DocDoku(cred);
  const id = {workspaceId:cred.space, number:'RN-0001',version:'B'};
  const fields = {passport_file:'RN-0001-B.pdf',...extra};
  if(selected!==undefined) fields.step_path=selected;
  const files = [base+file,base+'RN-0001.dxf',base+fields.passport_file];
  if(duplicates) files.push(fresh);
  if(selected?.startsWith('OTHER/')) files.push(selected);
  const part = {...id,name:'RN',status:'RELEASED',partIterations:[{...id,iteration:1,
    attachedFiles:files.map(fullName=>({fullName,name:fullName.split('/').pop()})),
    instanceAttributes:Object.entries(fields).map(([name,value])=>({name,value}))}]};
  p.get = async (url,bin) => {
    if(!bin) return part;
    assert.ok(url.startsWith('/files/'+base));
    return Buffer.from(url.endsWith('pdf')?'%PDF-1.4\n%%EOF':url.endsWith('dxf')?'SECTION\nEOF':url);
  };
  return p.read('RN-0001','B');
}
(async()=>{
  const item = await read(fresh);
  assert.equal(item.files[0].origin,fresh);
  assert.equal((await read(undefined,false)).files[0].origin,base+file);
  validate(item,'DEMO');
  await assert.rejects(read(undefined),{code:'ROLE'});
  await assert.rejects(read(fresh,false),{code:'ROLE'});
  await assert.rejects(read('OTHER/parts/RN-0001/B/1/'+file),{code:'PATH'});
  await assert.rejects(read(fresh,true,{image_path:base+'RN-0001.png'}),{code:'ROLE'});
  item.fields.step_path=base+file;
  assert.throws(()=>validate(item,'DEMO'),{code:'ORIGIN'});
  console.log('PASS explicit, unique, ambiguous, absent, foreign, optional and ZIP validation.');
})().catch(e=>{console.error(e);process.exitCode=1});
