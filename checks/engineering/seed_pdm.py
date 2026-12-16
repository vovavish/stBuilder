"""Populate a NEW isolated workspace of the R1 server. Never edits an existing release."""
import json,os,requests,secrets,sys
from pathlib import Path
root=Path(__file__).resolve().parent
private=Path(os.environ['PLM_PROBE_DIR'])
config=Path(os.environ['CH4_DIR'])/'pdm.json'
api='http://127.0.0.1:18001/docdoku-plm-server-rest/api'
s=requests.Session();s.trust_env=False
def call(method,path,**kw):
    r=s.request(method,api+path,timeout=90,**kw)
    if not r.ok:raise RuntimeError(method,path.split('/')[-1],r.status_code)
    return r
writer=json.loads((private/'writer.json').read_text())
reader=json.loads((private/'reader.json').read_text())
s.headers['Authorization']='Bearer '+call('POST','/auth/login',json=writer).headers['jwt']
if not config.exists() or '--new' in sys.argv:
    space='CAT'+secrets.token_hex(4).upper()
    prefix='/workspaces/'+space
    call('POST','/workspaces',json=dict(id=space,description='VKR catalog chapter 4',folderLocked=False))
    call('PUT',prefix+'/add-user',json={'login':reader['login']})
    call('PUT',prefix+'/user-access',json={'login':reader['login'],'membership':'READ_ONLY'})
    config.write_text(json.dumps(dict(space=space,**reader,eventToken=secrets.token_hex(32))),encoding='utf8')
else:
    space=json.loads(config.read_text())['space']
    prefix='/workspaces/'+space
print('Workspace',space,flush=True)
for i,ref in enumerate(json.loads((root.parent/'step/fixtures/dimensions.json').read_text())):
    code=ref['code']
    if '--only100' in sys.argv and i:continue
    part=prefix+'/parts/'+code+'-'
    create=dict(number=code,name='Насосный агрегат' if '--same-title' in sys.argv else 'Насосный агрегат '+code,standardPart=False,description='VKR synthetic data')
    for rev in (['A'] if '--initial' in sys.argv else ['A','B']):
        url=part+rev
        known=call('GET',prefix+'/parts').json()
        if not any(row['number']==code and row['version']==rev for row in known):
            if rev=='A':call('POST',prefix+'/parts',json=create)
            else:call('PUT',part+'A/newVersion',json=create)
        cur=call('GET',url).json()
        if cur['status']=='RELEASED':continue
        if not cur.get('checkOutUser') and cur.get('partIterations') and cur['partIterations'][-1].get('attachedFiles') and any(f['name']==code+'-'+rev+'.pdf' for f in cur['partIterations'][-1]['attachedFiles']):
            if '--hold' not in sys.argv or rev=='A':call('PUT',url+'/release')
            continue
        if not cur.get('checkOutUser'):cur=call('PUT',url+'/checkout').json()
        it=cur['partIterations'][-1]; n=str(it['iteration'])
        x,y,z=ref['xyz_mm']
        flow=int(code[-3:])+(5 if rev=='B' else 0)
        fields=dict(length_mm=x,width_mm=y,height_mm=z,flow_m3_h=flow,mass_g=[72000,114000,158000][i],power_kw=[7.5,11,18.5][i],head_m=[32,38,45][i])
        attrs=[dict(name=k,type='NUMBER',value=str(v)) for k,v in fields.items()]
        passport=code+'-'+rev+'.pdf'
        attrs.extend([dict(name='passport_file',type='TEXT',value=passport),dict(name='material',type='TEXT',value='Чугун')])
        call('PUT',url+'/iterations/'+n,json=dict(instanceAttributes=attrs,iterationNote='VKR '+rev,components=[],linkedDocuments=[]))
        folder=root/'fixtures' if i else root.parent/'pdm/fixtures'
        files=[(f.name,f) for f in (root.parent/'step/fixtures'/(code+'.step'),folder/(code+'.dxf'),folder/passport)]
        files.append((code+'.png',root.parents[1]/'docs/chapter-4-evidence/R2'/(code+'-Three.png')))
        old=[x['name'] for x in it.get('attachedFiles',[])]
        parts=[('upload',(name,f.read_bytes()[:512] if '--broken' in sys.argv and name.endswith('.step') else f.read_bytes(),'application/octet-stream')) for name,f in files if name not in old]
        if parts:call('POST','/files/'+space+'/parts/'+code+'/'+rev+'/'+n+'/attachedfiles',files=parts)
        call('PUT',url+'/checkin')
        if '--hold' in sys.argv and rev=='B':print(code,'WIP',flush=True);continue
        assert call('PUT',url+'/release').json()['status']=='RELEASED'
        print(code,rev,'RELEASED',flush=True)
