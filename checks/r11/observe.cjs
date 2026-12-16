// Start the compiled Nest application on an ephemeral loopback port. Events leave via stdout.
// Database and file access are restricted to a newly created R11 trial in the dedicated cluster.
const fs = require('node:fs'), path = require('node:path'), crypto = require('node:crypto');
const readline = require('node:readline');
const { createRequire } = require('node:module');
const home = process.env.R11_HOME, dbName = process.argv[2];
if (!/^r11_[0-9a-f]{16}$/.test(dbName)) throw Error('Invalid database name');
const backend = path.join(home, 'st_builder_backend');
process.chdir(backend);
const use = createRequire(path.join(backend,'package.json'));
const password = JSON.parse(fs.readFileSync(path.join(home,'.local','secrets.json'))).db;
const key = () => crypto.randomBytes(32).toString('hex');
const store = path.join(home,'trials',dbName);
fs.mkdirSync(store,{recursive:true});
const secrets = path.join(store,'server.json');
if(!fs.existsSync(secrets)) fs.writeFileSync(secrets,JSON.stringify({JWT_SECRET:key(),JWT_REFRESH_SECRET:key()}),{flag:'wx'});
Object.assign(process.env,JSON.parse(fs.readFileSync(secrets)),{
  DATABASE_URL:'postgresql://st_local:'+password+'@127.0.0.1:55435/'+dbName+'?schema=public',
  ENGINEERING_STORE:store,JWT_EXPIRES_IN:'2h',JWT_REFRESH_EXPIRES_IN:'3h'
});
const {NestFactory}=use('@nestjs/core');
const {ValidationPipe}=use('@nestjs/common');
const {AppModule}=use('./dist/app.module');
const {PrismaService}=use('./dist/prisma/prisma.service');
const {DocDoku}=use('./dist/engineering/sources');
const {Revisions}=use('./dist/engineering/revisions');
const {Jobs}=use('./dist/engineering/jobs');
const {Packages}=use('./dist/engineering/packages');
const {EngineeringStore}=use('./dist/engineering/storage');
const {performance}=require('node:perf_hooks');
const write = (type,fields={}) => process.stdout.write('@R11 '+JSON.stringify({type,mono:performance.now(),...fields})+'\n');
let failMode='', pause=false, activeJob=null;
// No generated or substituted data. A controlled fault is enabled only in E3.
function wrap(proto,name,fn){
  const method=proto[name];
  proto[name]=async function(...args){return fn(this,method.bind(this),args)};
}
wrap(DocDoku.prototype,'login',async(self,fn,args)=>{
  if(failMode==='source') self.base='http://127.0.0.1:1/r11-offline';
  return fn(...args);
});
wrap(DocDoku.prototype,'get',async(self,fn,args)=>{
  if(failMode==='file' && args[1] && args[0].endsWith('-B.pdf')) return fn(args[0]+'.unavailable',true);
  return fn(...args);
});
wrap(DocDoku.prototype,'latest',async(self,fn,args)=>{
  const items=await fn(...args);
  write('index',{n:items.length,changed:items.filter(x=>x.version!=='A').map(x=>[x.number,x.version]),
    requests:self.meter.requests,bytes:self.meter.bytes});
  return items;
});
wrap(DocDoku.prototype,'read',async(self,fn,args)=>{
  const result=await fn(...args);
  write('fetched',{code:result.code,revision:result.release,bytes:self.meter.bytes,requests:self.meter.requests});
  return result;
});
wrap(Packages.prototype,'export',async(self,fn,args)=>{
  write('compress'); const data=await fn(...args); write('package',{bytes:data.length}); return data;
});
wrap(Packages.prototype,'load',async(self,fn,args)=>{
  write('unpack');const data=await fn(...args);write('unpacked',{n:data.length});return data;
});
wrap(EngineeringStore.prototype,'convert',async(self,fn,args)=>{
  write('convert',{name:args[1]});const data=await fn(...args);
  write('converted',{ms:data.metrics.convertMs,bytes:data.bytes,hash:data.sha256});return data;
});
wrap(Revisions.prototype,'ingest',async(self,fn,args)=>{
  const rec=args[2],code=rec.code,revision=rec.release;
  write('ingest',{code,revision,job:activeJob});
  if(pause) {write('paused',{code});await new Promise(()=>{});}
  const r=await fn(...args);
  write('ready',{code,revision,job:activeJob,id:r.id,duplicate:r.duplicate,reused:r.reused});
  return r;
});
wrap(Jobs.prototype,'execute',async(self,fn,args)=>{
  const j=args[0]; activeJob=j.id;
  write('worker',{job:j.id,mode:j.mode,attempt:j.attempts+1});
  const result=await fn(...args);
  write('jobReturn',{job:j.id});activeJob=null;
  return result;
});
async function main(){
  const app=await NestFactory.create(AppModule,{logger:false,abortOnError:false});
  app.useGlobalPipes(new ValidationPipe());
  await app.listen(0,'127.0.0.1');
  const db=app.get(PrismaService);
  write('server',{url:await app.getUrl(),pid:process.pid});
  const lines=readline.createInterface({input:process.stdin});
  for await(const raw of lines){
    const c=JSON.parse(raw);
    if(c.op==='close')break;
    if(c.op==='set'){
      const data={mode:c.mode,nextCheck:null};
      await db.engineeringSource.update({where:{id:c.source},data});
    }
    if(c.op==='fault'){failMode=c.fault||'';pause=!!c.pause;}
    if(c.op==='bindings'){
      const rows=await db.externalBinding.findMany({where:{sourceId:c.source},select:{productId:true,externalKey:true}});
      write('bindings',{rows});
    }
    if(c.op==='stats')write('stats',{cpu:process.cpuUsage(),rss:process.memoryUsage().rss});
    write('ack',{op:c.op});
  }
  await app.close();
}
main().then(()=>process.exit(0)).catch(e=>{write('fatal',{error:e.code||e.name});process.exit(1)});
