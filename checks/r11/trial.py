"""One independent trial: fresh application DB, files, process and HTTP client."""
from pathlib import Path
import os,sys,subprocess,threading,time,json,secrets,psutil,requests,hashlib,datetime,statistics,traceback
from seed import home,plm,private,read
from fixtures import code,digest
ROOT=Path(__file__).resolve().parent
OUT=home/'out'
now=time.perf_counter
def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='milliseconds')
def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.part')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')),encoding='utf8')
    tmp.replace(path)
def getclock(clock):return round((now()-clock)*1000,3)
def require(test,msg):
    if not test:raise ValueError(msg)
def wait_until(t):
    while t>now():time.sleep(max(0,min(.25,t-now())))
class Probe:
    def __init__(self,pid):
        self.p=psutil.Process(pid);self.lock=threading.Event();self.values=[];self.thread=None
    def sample(self):
        while not self.lock.is_set():
            try:
                family=[self.p]+self.p.children(recursive=True)
                rss=0;cpu={}
                for p in family:
                    try:
                        x=p.cpu_times()
                        cpu[p.pid]=round((x.user+x.system)*1000,3)
                        rss+=p.memory_info().rss
                    except psutil.Error:pass
                self.values.append([getclock(self.start),rss,cpu])
            except psutil.Error:pass
            self.lock.wait(.25)
    def begin(self):
        self.start=now()
        self.thread=threading.Thread(target=self.sample,daemon=True)
        self.thread.start()
    def result(self):
        self.lock.set();self.thread.join()
        cpu={}
        for _,_,v in self.values:cpu.update(v)
        first=self.values[0][2] if self.values else {}
        return dict(samples=len(self.values),rssPeak=max((s[1] for s in self.values),default=0),
                    cpuMs=round(sum(a-first.get(k,0) for k,a in cpu.items()),3))
class Trial:
    def __init__(self,key,name,mode,series,rep=1):
        self.key=key; self.mode=mode; self.name=name; self.series=series
        self.space=read(private/(key+'.json'))['space']
        self.size=read(private/(key+'.ready'))['size']
        self.fixtures=OUT/'fixtures'/f'catalog-{self.size}.json'
        self.refs=read(self.fixtures)['records']
        self.file=OUT/series/(name+'.json')
        if self.file.exists():raise FileExistsError(self.file)
        self.log=[];self.calls=[];self.audit=[];self.changes=[];self.monitor=None
        self.info=dict(runId=name,mode=mode,series=series,repeat=rep,size=self.size,workspace=self.space,
                       fixtureSha256=digest(self.fixtures.read_bytes()),at=utc(),status='started')
        self.db='r11_'+secrets.token_hex(8)
        self.area=home/'trials'/self.db
        self.client=requests.Session();self.client.trust_env=False
        self.zero=now();self.p=None;self.threads=[]
    def stamp(self):return getclock(self.zero)
    def record(self,stage,**kw):
        entry={'t':self.stamp(),'type':stage,**kw}
        self.log.append(entry)
        return entry
    def newdb(self):
        pgenv={**os.environ,'PGPASSWORD':read(home/'.local/secrets.json')['db']}
        cmd=[str(Path(os.environ['PG_BIN'])/'createdb.exe'),'-h','127.0.0.1','-p','55435','-w','-U','st_local','-T','st_builder_r0',self.db]
        subprocess.run(cmd,env=pgenv,check=True,timeout=60)
    def boot(self):
        self.p=subprocess.Popen(['node','--max-old-space-size=2200',str(ROOT/'observe.cjs'),self.db],
           cwd=home,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,encoding='utf8',
           errors='replace',bufsize=1,creationflags=subprocess.CREATE_NO_WINDOW)
        def receive(p):
            for line in p.stdout:
                if line.startswith('@R11 '):
                    item=json.loads(line[5:]);item['t']=self.stamp();self.log.append(item)
        start=len(self.log)
        thread=threading.Thread(target=receive,args=(self.p,),daemon=True)
        thread.start();self.threads.append(thread)
        self.url=self.await_event('server',start,45)['url']
    def await_event(self,kind,start,timeout,**values):
        limit=now()+timeout
        while now()<limit:
            while len(self.log)>start:
                row=self.log[start];start+=1
                if row['type']=='fatal':raise RuntimeError(row['error'])
                if row['type']==kind and all(row.get(k)==v for k,v in values.items()):return row
            if self.p.poll()!=None:raise RuntimeError('Node ended '+str(self.p.returncode))
            time.sleep(.01)
        raise TimeoutError(kind)
    def control(self,op,**kw):
        idx=len(self.log)
        self.p.stdin.write(json.dumps(dict(op=op,**kw))+'\n');self.p.stdin.flush()
        self.await_event('ack',idx,20,op=op)
        return self.log[idx:]
    def http(self,path,body=None,**kwargs):
        method='POST' if body is not None or 'files' in kwargs else 'GET'
        r=self.client.request(method,self.url+path,json=body,timeout=300,**kwargs)
        require(200<=r.status_code<300,(path,r.status_code,r.text[:120] if r.url.endswith('/runs') else ''))
        return r
    def start(self):
        self.newdb();self.boot()
        account={'email':self.db+'@example.invalid','password':secrets.token_hex(16)}
        auth=self.http('/auth/local/signup',account).json()
        self.client.headers['Authorization']='Bearer '+auth['access_token']
        self.slug=self.db.replace('_','-')
        self.site=self.http('/user-sites/create',dict(site_name='R11',site_address=self.slug)).json()['id']
        self.prefix='/engineering/sites/'+str(self.site)
        self.pub='/engineering/public/'+self.slug
        resp=self.http(self.prefix+'/pdm',dict(space=self.space,**read(plm/'reader.json'))).json()
        self.source=resp['id']
        require(len(resp['items'])>=self.size,'PDM list truncated')
        self.control('set',source=self.source,mode='A3' if self.mode=='A3' else 'MANUAL')
        self.info['source']=self.source
        return self
    def begin(self):
        self.zero=now(); self.log.clear(); self.calls.clear()
        self.info['t0utc']=utc()
        self.monitor=Probe(self.p.pid);self.monitor.begin()
    def end(self):
        self.info['measuredMs']=self.stamp()
        self.info['process']=self.monitor.result()
        self.info['processSamples']=self.monitor.values
        self.monitor=None
    def close(self):
        if self.monitor:self.end()
        if self.p and self.p.poll() is None:
            try:
                self.p.stdin.write('{"op":"close"}\n'); self.p.stdin.flush()
                self.p.wait(timeout=12)
            except Exception:self.p.kill();self.p.wait()
        self.client.close()
    def save(self,status='ok'):
        self.info.update(status=status,ended=utc(),events=self.log,calls=self.calls,checks=self.audit,changes=self.changes)
        write(self.file,self.info)
    def finish(self,id,timeout=480):
        start=now()
        while now()-start<timeout:
            self.await_event('jobReturn',0,timeout,job=id)
            result=self.http(self.prefix+'/runs/'+str(id)).json()
            if result['state'] in ['DONE','FAILED']:return result
            time.sleep(.07)
        raise TimeoutError('completion')
    def collect(self,call,job):
        call['job']=job['id']
        row=self.finish(job['id'])
        call.update(doneMs=self.stamp(),requests=call.get('exportRequests',0)+row['requests'],
                    sourceBytes=call.get('exportBytes',0)+(row['bytes'] if row['mode']!='A1' else 0),
                    rows=len(row['result']),state=row['state'],attempts=row['attempts'],
                    error=(row['problem'] or {}).get('code'))
        if row['state']=='DONE':
            rs=[r['t'] for r in self.log if r['type']=='ready' and r['job']==job['id']]
            require(len(rs)==len(row['result']),('ready count',len(rs),len(row['result'])))
            call['lastReadyMs']=max(rs,default=call['doneMs'])
        return row
    def request(self,which=None,selection=None,expect=True):
        which=which or self.mode
        call=dict(startMs=self.stamp(),mode=which,trigger='export' if which=='A1' else 'poll' if which=='A2' else 'reconcile')
        self.calls.append(call)
        if which=='A1':
            response=self.http(self.prefix+'/export',selection or {})
            call.update(exportEndMs=self.stamp(),exportBytes=int(response.headers['X-Source-Bytes']),
                        exportRequests=int(response.headers['X-Source-Requests']),zipBytes=len(response.content))
            job=self.http(self.prefix+'/packages',files={'file':('r11.zip',response.content,'application/zip')}).json()
        else:job=self.http(self.prefix+'/runs',selection or {}).json()
        call['acceptedMs']=self.stamp()
        row=self.collect(call,job)
        if expect:require(row['state']=='DONE' and row['mode']==which,('job',row['state'],row.get('problem')))
        return row
    def verify(self,changed=(),*,latest=None):
        start=self.stamp()
        products=self.http(self.prefix).json()['products']
        links=next(v['rows'] for v in self.control('bindings',source=self.source) if v['type']=='bindings')
        require(len(links)==self.size and {v['productId']:v['externalKey'] for v in links}==
                {p['id']:p['code'] for p in products},'bindings')
        require(len(products)==self.size and {p['code'] for p in products}==set(self.refs),'product set')
        seen=set();num=0; state={}
        for p in products:
            k=p['code']; versions=['A','B'] if k in changed else ['A']
            if latest is not None:versions=latest[k]
            require(sorted(v['version'] for v in p['revisions'])==sorted(x+'.1' for x in versions),('versions',k,versions))
            for r in p['revisions']:
                rev=r['version'].split('.')[0];ref=self.refs[k][rev];num+=1
                attrs={a['name']:[float(a['value']) if a['unit'] else a['value'],a['unit']] for a in r['attributes']}
                require(len(r['attributes'])==8 and attrs==ref['values'] and r['title']==ref['title'],('values',k,rev))
                require(len(r['files'])==4 and {f['role'] for f in r['files']}==set(ref['files']),('roles',k))
                require(r['modelHash']==ref['glb'],('GLB',k,r['modelHash']))
                for f in r['files']:
                    v=ref['files'][f['role']]; expected=f"{self.space}/parts/{k}/{rev}/1/"
                    require(f['sha256']==v['sha256'] and f['name']==v['name'] and
                            f['origin'] in {expected+v['name'],expected+'attachedfiles/'+v['name']},('file',k,rev,f['role']))
                for h in [r['modelHash']]+[f['sha256'] for f in r['files']]:
                    if h not in seen:
                        require(digest((self.area/'objects'/h).read_bytes())==h,('blob',k))
                        seen.add(h)
                state[k,rev]=r
        self.audit.append(dict(at=self.stamp(),durationMs=round(self.stamp()-start,3),products=len(products),
                               revisions=num,bindings=len(links),distinctVerifiedHashes=len(seen)))
        return state
    def approve(self,r):
        return self.http(self.prefix+'/revisions/'+str(r['revisionId'])+'/publish',{}).json()
    def guest(self):
        client=requests.Session();client.trust_env=False
        rows=client.get(self.url+self.pub+'/catalog',timeout=20).json()['items']
        data={}
        for card in rows:
            hashes={}
            for f in card['files']:
                b=client.get(self.url+f['url'],timeout=10)
                require(b.ok and digest(b.content)==f['sha256'],'guest file')
                hashes[f['role']]=f['sha256']
            data[card['code']]={'version':card['version'],'hashes':hashes}
        client.close()
        return data

def initial(key,name,mode,series='pilot',rep=1):
    t=Trial(key,name,mode,series,rep)
    try:
        t.start();t.begin()
        result=t.request()
        t.end()
        require(len(result['result'])==t.size and not any(v['duplicate'] for v in result['result']),'count')
        require(sum(not v['reused'] for v in result['result'])==1,'conversion count')
        t.info['readyMs']=t.calls[0]['lastReadyMs']
        state=t.verify()
        require(all(r['state']=='READY' for r in state.values()),'candidate states')
        require(not t.guest(),'unauthorized publish')
        t.save()
        print('OK',name,round(t.info['readyMs']/1000,3),'s',t.calls[0]['requests'],t.info['process'],flush=True)
    except Exception as e:
        t.info['error']=str(e)[:230];t.save('failed')
        print('FAILED',name,type(e).__name__,str(e)[:220],flush=True)
        raise
    finally:t.close()

if __name__=='__main__':
    for mode in sys.argv[2:]:initial(sys.argv[1],sys.argv[1]+'-'+mode+'-'+secrets.token_hex(2),mode)
