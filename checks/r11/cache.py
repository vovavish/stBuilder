"""Supplementary E0/E6 verification on three original pumps in the frozen API.
Uses only the read account of the source. All writes happen in a fresh R11 DB/store.
"""
from series import check,measuring,PLAN
from trial import *
def verify_catalog(t,ref):
    data=t.http(t.prefix).json()['products']
    bindings=next(v['rows'] for v in t.control('bindings',source=t.source) if v['type']=='bindings')
    require(len(data)==len(bindings)==3,'expected three products')
    require({x['id']:x['code'] for x in data}=={x['productId']:x['externalKey'] for x in bindings},'links')
    actual={}
    for p in data:
        [r]=p['revisions'];k=p['code']
        require(r['state']=='READY' and r['version']=='B.1','candidate')
        h={f['role']:f['sha256'] for f in r['files']};h['model']=r['modelHash']
        require(all(f['origin'].startswith(t.space+'/parts/'+k+'/B/1/') for f in r['files']),'origin')
        for sha in h.values():require(digest((t.area/'objects'/sha).read_bytes())==sha,'local file')
        attrs={v['name']:[float(v['value']) if v['unit'] else v['value'],v['unit']] for v in r['attributes']}
        actual[k]=dict(version=r['version'],values=attrs,sha256=h)
    require(ref==actual and not t.guest(),'different from E0 or published')
    t.audit.append(dict(products=3,bindings=3,revisions=3,records=actual))
def run(n,mode,ref):
    name=f'e6-reuse-{n:02}-{mode}'
    path=OUT/'E6'/(name+'.json')
    if path.exists():
        require(read(path)['status']=='ok',name)
        return
    # Trial's constructor expects a pre-existing catalogue. Replace its metadata
    # before connecting. It never reads or changes any part of the load-test workspace.
    t=Trial('e1-10',name,mode,'E6',n)
    config=Path(os.environ['CH4_DIR'])/'pdm.json'
    t.space=read(config)['space'];t.size=3
    t.info.update(workspace=t.space,size=3,fixtureSha256=digest(json.dumps(ref,sort_keys=True).encode()),profile='original-NA')
    try:
        t.start();t.begin()
        samples=[]
        products=sorted(ref)
        order=products[(n-1)%3:]+products[:(n-1)%3]
        for warm in [False,True]:
            for k in order:
                start=len(t.log)
                # An explicit release forces manual A2 in the controller. Only a code
                # is supplied for an A3 reconciliation. B.1 is checked in the result.
                job=t.request(selection=dict(code=k) if mode=='A3' else dict(code=k,release='B'))
                [r]=job['result']
                require(r['code']==k and r['reused']==warm and r['duplicate']==warm,'cache mode')
                events=t.log[start:]
                stamp=lambda stage:next(e['t'] for e in events if e['type']==stage)
                require(sum(e['type']=='convert' for e in events)==int(not warm),'converter launch')
                samples.append(dict(code=k,cached=warm,stageMs=round(stamp('ready')-stamp('ingest'),3),
                    converterMs=None if warm else round(stamp('converted')-stamp('convert'),3),
                    routeMs=round(stamp('ready')-t.calls[-1]['startMs'],3)))
            verify_catalog(t,ref)
        t.end();t.info['samples']=samples;t.save()
        print(utc(),name,'all 3 conversions and 3 cache hits verified',flush=True)
    except Exception as e:
        t.info['error']=str(e)[:150];t.save('failed');raise
    finally:t.close()
if __name__=='__main__':
    with measuring():
        check()
        ref=read(ROOT.parents[1]/'docs/chapter-4-evidence/implementation/catalog/E0.json')
        data=ref['A1']['records']
        require(data==ref['A2']['records']==ref['A3']['records'],'E0')
        for n,m in enumerate(('A1','A2','A3','A2','A1'),1):run(n,m,data)
