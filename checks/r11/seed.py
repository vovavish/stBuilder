"""Create isolated R11 test workspaces in DocDokuPLM. Never writes to released versions."""
import argparse,concurrent.futures,json,os,requests,secrets,sys,threading,time
from pathlib import Path
from fixtures import row,code
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engineering'))
from e2 import make_plan
home=Path(os.environ['R11_HOME'])
private=home/'private'
base='http://127.0.0.1:18001/docdoku-plm-server-rest/api'
plm=Path(os.environ['PLM_PROBE_DIR'])
def read(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def session(role='writer'):
    s=requests.Session();s.trust_env=False
    res=s.post(base+'/auth/login',json=read(plm/(role+'.json')),timeout=35)
    res.raise_for_status()
    s.headers['Authorization']='Bearer '+res.headers['jwt']
    return s
def call(s,method,path,**kw):
    r=s.request(method,base+path,timeout=75,**kw)
    if not r.ok:raise RuntimeError(method,path,r.status_code)
    return r

def workspace(key):
    file=private/(key+'.json')
    if file.exists():return read(file)['space']
    s=session()
    space='CAT'+secrets.token_hex(4).upper()
    path='/workspaces/'+space
    login=read(plm/'reader.json')['login']
    call(s,'POST','/workspaces',json=dict(id=space,description='R11 '+key,folderLocked=False))
    call(s,'PUT',path+'/add-user',json=dict(login=login))
    call(s,'PUT',path+'/user-access',json=dict(login=login,membership='READ_ONLY'))
    with file.open('x') as f:json.dump(dict(space=space,key=key),f)
    return space

def prepare(s,space,i,rev,action,exists=False):
    spec,blobs=row(i,rev)
    prefix='/workspaces/'+space
    k=spec['code']
    part=prefix+'/parts/'+k+'-'
    url=part+rev
    create=dict(number=k,name=spec['title'],standardPart=False,description='R11 synthetic test series')
    if not exists:
        if rev=='A': call(s,'POST',prefix+'/parts',json=create)
        else: call(s,'PUT',part+chr(ord(rev)-1)+'/newVersion',json=create)
    cur=call(s,'GET',url).json()
    if cur['status']=='RELEASED':return
    if not cur.get('checkOutUser') and cur.get('partIterations'):
        last=cur['partIterations'][-1]
        if any(f['name']==spec['fields']['passport_file'] for f in last.get('attachedFiles',[])):
            if action=='release':call(s,'PUT',url+'/release')
            return
    if not cur.get('checkOutUser'):cur=call(s,'PUT',url+'/checkout').json()
    it=cur['partIterations'][-1];n=str(it['iteration'])
    assert n=='1',(space,k,rev,n)
    attrs=[dict(name=name,type='TEXT' if isinstance(v,str) else 'NUMBER',value=str(v)) for name,v in spec['fields'].items()]
    call(s,'PUT',url+'/iterations/'+n,json=dict(instanceAttributes=attrs,iterationNote='R11 benchmark '+rev,components=[],linkedDocuments=[]))
    existing={f['name'] for f in it.get('attachedFiles',[])}
    files=[('upload',(name,data,'application/octet-stream')) for name,data in blobs.values() if name not in existing]
    if files:call(s,'POST',f'/files/{space}/parts/{k}/{rev}/{n}/attachedfiles',files=files)
    call(s,'PUT',url+'/checkin')
    if action=='release':assert call(s,'PUT',url+'/release').json()['status']=='RELEASED'

def create_set(key,size,changes,workers=3):
    mark=private/(key+'.ready')
    if mark.exists():
        print('Already seeded',key,flush=True);return
    space=workspace(key);t=time.monotonic()
    prefix='/workspaces/'+space+'/parts'
    conn=session()
    initial={(r['number'],r['version']):r['status'] for r in call(conn,'GET',prefix).json()}
    tls=threading.local()
    def run(i):
        if not hasattr(tls,'s'):tls.s=session()
        for rev in ('AB' if i in changes else 'A'):
            known=initial.get((code(i),rev))
            if known=='RELEASED':continue
            for attempt in range(3):
                try:
                    prepare(tls.s,space,i,rev,'release' if rev=='A' else 'hold',known is not None)
                    break
                except Exception as exc:
                    if attempt==2: raise
                    print('Retry',key,i,rev,type(exc).__name__,str(exc)[:115],flush=True)
                    time.sleep(1+attempt)
                    tls.s=session()
                    exists=tls.s.get(base+prefix+'/'+code(i)+'-'+rev,timeout=30)
                    known='WIP' if exists.ok else None
    print('Start',key,size,len(changes),space,flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for count,_ in enumerate(pool.map(run,range(1,size+1)),1):
            if count%100==0:print(key,count,round(time.monotonic()-t,2),flush=True)
    heads=call(session('reader'),'GET',prefix).json()
    actual={(h['number'],h['version']):h['status'] for h in heads}
    expect={(code(i),'A'):'RELEASED' for i in range(1,size+1)}
    expect.update({(code(i),'B'):'WIP' for i in changes})
    assert actual==expect and len(heads)==len(expect),(key,len(heads),len(expect))
    mark.write_text(json.dumps(dict(key=key,size=size,wip=sorted(changes))))
    print('READY',key,size,len(heads),round(time.monotonic()-t,2),flush=True)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('sets',nargs='+')
    a.add_argument('--workers',type=int,default=3)
    args=a.parse_args()
    for key in args.sets:
        if key.startswith('e2-'):
            n=int(key.split('-')[1])
            changes=[v['item'] for v in make_plan(20261217,'plan')['sessions'][n-1]['changes']]
            create_set(key,100,changes,args.workers)
        elif key.startswith('e1-'):create_set(key,int(key.split('-')[1]),[],args.workers)
        else:create_set(key,10,[1,2,3,4],args.workers)
