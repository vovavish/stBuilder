"""HTTP checks of an isolated catalog. Private accounts never enter evidence-local."""
from pathlib import Path
import os,sys,json,time,requests,secrets,hashlib,io,zipfile,uuid
from datetime import datetime,timezone
work=Path(os.environ['CH4_DIR'])
state=work/'client.json'
out=work/'measurements'
out.mkdir(exist_ok=True)
base=os.environ.get('CATALOG_API','http://127.0.0.1:3100')
pdm=json.loads((work/'pdm.json').read_text())
c=requests.Session();c.trust_env=False
guest=requests.Session();guest.trust_env=False
def api(method,path,expected=(200,201,202),client=c,**kw):
    r=client.request(method,base+path,timeout=120,**kw)
    assert r.status_code in expected,(path,r.status_code,r.text[:145] if r.status_code>=400 else '-')
    return r
def log(name,**kw):
    rec=dict(at=datetime.now(timezone.utc).isoformat(),check=name,**kw)
    with (out/'checks.ndjson').open('a',encoding='utf8') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
    print(name,kw,flush=True)
def create():
    slug='pump-'+secrets.token_hex(4)
    account={'email':slug+'@example.invalid','password':secrets.token_hex(18)}
    token=api('POST','/auth/local/signup',json=account).json()['access_token']
    c.headers['authorization']='Bearer '+token
    site=api('POST','/user-sites/create',json=dict(site_name='Насосные агрегаты',site_address=slug)).json()
    return dict(account=account,slug=slug,site=site['id'])
def login(info):
    token=api('POST','/auth/local/signin',json=info['account']).json()['access_token']
    c.headers['authorization']='Bearer '+token
def call(path,body=None,method=None,**kw):
    if body is not None:kw['json']=body
    return api(method or ('POST' if body is not None else 'GET'),prefix+path,**kw)
def public():return api('GET',pub+'/catalog',client=guest).json()['items']
def all_files(cards):
    return {(p['code'],f['role']):hashlib.sha256(api('GET',f['url'],client=guest).content).hexdigest() for p in cards for f in p['files']}
def wait(job,expected=None):
    t=time.monotonic()
    while time.monotonic()-t<240:
        r=call('/runs/'+str(job['id'])).json()
        if r['state'] not in ('QUEUED','RUNNING'):break
        time.sleep(.35)
    assert r['state']==('FAILED' if expected else 'DONE'),(r['id'],r['stage'],r['problem'])
    if expected:assert r['problem']['code']==expected,r['problem']
    assert all(v not in json.dumps(r) for v in (pdm['login'],pdm['password'],info['account']['email']))
    (out/f"run-{r['id']}.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
    log('job',id=r['id'],mode=r['mode'],state=r['state'],error=expected,requests=r['requests'],bytes=r['bytes'],rows=len(r['result']))
    return r
def run(body,expected=None):
    job=call('/runs',body,expected=(202,)).json()
    assert job['state']=='QUEUED'
    return wait(job,expected)
def upload(data,expected=None):
    return wait(call('/packages',method='POST',files={'file':('catalog.zip',data,'application/zip')}).json(),expected)
def snapshot(body):
    r=call('/export',body)
    log('export',bytes=len(r.content),sourceBytes=int(r.headers['X-Source-Bytes']),requests=int(r.headers['X-Source-Requests']))
    return r.content
def damage(data,kind):
    z=zipfile.ZipFile(io.BytesIO(data))
    payload={n:z.read(n) for n in z.namelist()}
    m=json.loads(payload['manifest.json'])
    step=next(f for f in m['products'][0]['files'] if f['role']=='step')
    payload[step['path']]=payload[step['path']][:256]
    if kind=='step':
        step['bytes']=256
        step['sha256']=hashlib.sha256(payload[step['path']]).hexdigest()
        p=m['products'][0]
        for f in p['files']:f['origin']=f['origin'].replace('/'+p['release']+'/','/ERR/')
        p['release']='ERR'
        payload['manifest.json']=json.dumps(m).encode()
        for f in p['files']:
            path=f['path'];f['path']=path.replace('/A.1/','/ERR.1/').replace('/B.1/','/ERR.1/');payload[f['path']]=payload.pop(path)
        payload['manifest.json']=json.dumps(m).encode()
    if kind=='path':payload['../unlisted']=b'file'
    dest=io.BytesIO()
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as dst:
        for path,content in payload.items():dst.writestr(path,content)
    return dest.getvalue()
def schedule(mode,selection=None):
    return call('/schedule',{'mode':mode,'selection':selection or []},'PUT').json()
def approve(rid,action='publish'):return call('/revisions/'+str(rid)+'/'+action,{}).json()
def setup():
    other=create()
    api('GET',prefix,expected=(404,))
    login(info)
    call('/pdm',dict(pdm,password=secrets.token_hex(9)),expected=(422,))
    response=call('/pdm',pdm).json()
    assert len(response['items'])>=3
    assert pdm['password'] not in json.dumps(call('').json())
    log('K1',site=info['site'],source=response['id'],objects=len(response['items']))
def first():
    setup()
    if any(x['status']=='WIP' and x['number']=='NA-100' for x in call('/items').json()):
        run({'code':'NA-100','release':'B'},'STATUS')
    records=[]
    for code in ['NA-100','NA-160','NA-250']:
        result=run({'code':code,'release':'A'})
        records+=result['result']
    assert len(records)==3
    for r in records:
        if not r['duplicate']:approve(r['id'])
    cards=public()
    assert len(cards)==3 and all(x['version']=='A.1' for x in cards)
    expected={(x['code'],f['role']):f['sha256'] for x in cards for f in x['files']}
    assert expected==all_files(cards)
    for x in cards:
        url=x['files'][0]['url'].rsplit('/',1)[0]
        for role in ['step','tmp','original']:api('GET',url+'/'+role,client=guest,expected=(404,))
    api('GET',prefix,client=guest,expected=(401,))
    log('K12',available=len(expected),protected=['step','tmp','original','dashboard'])
    b=dict(code='NA-100',release='A')
    data=snapshot(b)
    (work/'A.zip').write_bytes(data)
    duplicate=upload(data)['result'][0]
    assert duplicate['duplicate'] and duplicate['id']==records[0]['id']
    log('K2',reimportId=duplicate['id'])
    upload(damage(data,'hash'),'CHECKSUM')
    upload(damage(data,'path'),'PACKAGE')
    upload(damage(data,'step'),'STEP')
    assert all_files(public())==expected
    log('K5/K11',retained=len(expected))
    schedule('A3')
def second():
    schedule('MANUAL')
    result=run({})
    assert len(result['result'])==3
    cards=public()
    old=next(p for p in cards if p['code']=='NA-100')
    products=call('').json()['products']
    rev=next(r for r in products[0]['revisions'] if r['version']=='B.1')
    assert next(f for f in rev['files'] if f['role']=='passport')['name']=='NA-100-B.pdf'
    assert next(f for f in rev['files'] if f['role']=='step')['unchanged']
    assert not next(f for f in rev['files'] if f['role']=='passport')['unchanged']
    attr=next(a for a in rev['attributes'] if a['name']=='Подача')
    if old['version']=='A.1':
        assert attr['before']=='100' and attr['value']=='105'
        approve(rev['revisionId'])
        api('GET',old['files'][0]['url'],client=guest,expected=(404,))
    assert next(p for p in public() if p['code']=='NA-100')['version']=='B.1'
    log('K4/K9',fromFlow=100,toFlow=105,passport='NA-100-B.pdf',unchangedModel=rev['modelHash'])
    for p in products[1:]:
        cand=next(r for r in p['revisions'] if r['version']=='B.1')
        if cand['state']=='READY':approve(cand['revisionId'])
    data=snapshot({})
    (work/'B.zip').write_bytes(data)
    r1=upload(data)
    schedule('A3')
    r3=run({})
    def key(r):return {item['code']:item['composition'] for item in r['result']}
    assert len(key(r1))==3 and key(r1)==key(result)==key(r3)
    log('E0-repeat',hashes=key(r1))
    schedule('MANUAL')
if not state.exists() or '--new' in sys.argv:
    info=create()
    state.write_text(json.dumps(info))
else:
    info=json.loads(state.read_text());login(info)
prefix='/engineering/sites/'+str(info['site'])
pub='/engineering/public/'+info['slug']
if __name__=='__main__':
    if sys.argv[1]=='first':first()
    if sys.argv[1]=='second':second()
    if sys.argv[1]=='state':
        d=call('').json();print(info['slug'],[(p['code'],[(r['version'],r['state']) for r in p['revisions']]) for p in d['products']]);print([(x['id'],x['state'],x.get('problem')) for x in d['runs'][:6]])
