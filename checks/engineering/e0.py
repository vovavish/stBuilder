"""Independent E0 control: empty site per approach, single released B.1 set, same local references."""
import scenario as x
import hashlib,json,time,sys
from pathlib import Path
root=Path(__file__).resolve().parent
dims=json.loads((root.parent/'step/fixtures/dimensions.json').read_text())
report={}
def reference(i,row):
    code=row['code']
    folder=root/'fixtures' if i else root.parent/'pdm/fixtures'
    files={'step':root.parent/'step/fixtures'/(code+'.step'),'drawing':folder/(code+'.dxf'),
           'passport':folder/(code+'-B.pdf'),'image':root.parents[1]/'docs/chapter-4-evidence/R2'/(code+'-Three.png'),
           'model':root.parent/'step/generated'/(code+'.glb')}
    a,b,c=row['xyz_mm']
    fields={'Длина':(a,'мм'),'Ширина':(b,'мм'),'Высота':(c,'мм'),'Масса':([72,114,158][i],'кг'),
        'Подача':([105,165,255][i],'м³/ч'),'Напор':([32,38,45][i],'м'),'Мощность':([7.5,11,18.5][i],'кВт'),'Материал корпуса':('Чугун','')}
    return fields,{role:hashlib.sha256(path.read_bytes()).hexdigest() for role,path in files.items()}
def inspect(mode,job):
    assert job['mode']==mode and len(job['result'])==3
    assert not any(v['duplicate'] or v['reused'] for v in job['result'])
    dashboard=x.call('').json()
    assert len(dashboard['products'])==3
    results={}
    for i,row in enumerate(dims):
        code=row['code']
        p=next(v for v in dashboard['products'] if v['code']==code)
        [r]=p['revisions']
        assert r['version']=='B.1' and r['state']=='READY'
        assert all(m['origin'].startswith(x.pdm['space']+'/parts/'+code+'/B/1/') for m in r['files'])
        properties={a['name']:(float(a['value']) if a['unit'] else a['value'],a['unit']) for a in r['attributes']}
        hashes={f['role']:f['sha256'] for f in r['files']};hashes['model']=r['modelHash']
        assert (properties,hashes)==reference(i,row),(mode,code)
        results[code]=dict(values=properties,sha256=hashes,version=r['version'])
    report[mode]=dict(job=job['id'],records=results)
    x.log('E0',mode=mode,id=job['id'],products=len(results))
    x.schedule('MANUAL')
for mode in ['A1','A2','A3']:
    x.info=x.create()
    x.prefix='/engineering/sites/'+str(x.info['site'])
    x.call('/pdm',x.pdm)
    if mode=='A1':
        raw=x.snapshot({})
        job=x.upload(raw)
    else:
        x.schedule(mode)
        for i in range(50):
            rows=x.call('').json()['runs']
            if rows:break
            time.sleep(.3)
        job=x.wait(rows[0])
    inspect(mode,job)
assert report['A1']['records']==report['A2']['records']==report['A3']['records']
(x.out/'E0.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
x.log('E0-complete',approaches=3,products=3,checksumsPerProduct=5,attributesPerProduct=8)
rule={'field':'flow_m3_h','rawUnit':'unknown','name':'Подача'}
m=x.call('/profile',rule,'PUT').json()
assert m['version']==2
bad=x.run({'code':'NA-100','release':'B'},'UNIT')
assert bad['problem']['product']=='NA-100' and bad['problem']['fix']
rule['rawUnit']='м³/ч'
m=x.call('/profile',rule,'PUT').json()
assert m['version']==3
ok=x.run({'code':'NA-100','release':'B'})
assert ok['result'][0]['reused']
x.log('K3',profileVersions=[1,2,3],error=bad['problem']['code'],restored=ok['id'])
