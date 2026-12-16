"""Local R1 probe only. The isolated DocDoku instance sends mail to MailHog."""
from pathlib import Path
from datetime import datetime, timezone
from hashlib import sha256
import json, os, secrets, requests, time
home=Path(__file__).resolve().parent
api="http://127.0.0.1:18001/docdoku-plm-server-rest/api"
private=Path(os.environ.get('PLM_PROBE_DIR',home/'.local'))
private.mkdir(parents=True,exist_ok=True)
cred=private/'writer.json'
s=requests.Session()
s.trust_env=False
changes=[]
def call(method,path,**kwargs):
    r=s.request(method,api+path,timeout=45,**kwargs)
    print(method,path if '/users/' not in path else 'membership/subscription',r.status_code,flush=True)
    changes.append(dict(utc=datetime.now(timezone.utc).isoformat(),method=method,path=path.replace('/users/'+reader['login']+'/', '/users/reader/') if '/users/' in path and 'reader' in globals() else path,status=r.status_code))
    if not r.ok:
        if 'accounts' not in path and '/auth/' not in path: print(r.text[:210])
        raise SystemExit(1)
    return r
def create_user(file):
    if not file.exists():
        identity={'login':'vkr'+secrets.token_hex(4),'password':secrets.token_hex(14)+'Q1a'}
        file.write_text(json.dumps(identity))
        name=identity['login']
        r=call('POST','/accounts/create',json=dict(login=name,name='VKR Control',email=name+'@example.org',
            language='en',timeZone='Europe/Moscow',newPassword=identity['password']))
        print('account status',r.status_code)
    return json.loads(file.read_text())
def login(identity):
    s.headers.pop('Authorization',None)
    s.cookies.clear()
    r=call('POST','/auth/login',json=identity)
    assert not r.json().get('admin')
    s.headers['Authorization']='Bearer '+r.headers['jwt']
    call('GET','/accounts/me')
writer=create_user(cred)
login(writer)
ws='VKR'+secrets.token_hex(4).upper()
space='/workspaces/'+ws
call('POST','/workspaces',json=dict(id=ws,description='stBuilder R1 test',folderLocked=False))
part=space+'/parts/NA-100-'
creation=dict(number='NA-100',name='Pump NA-100',standardPart=False,description='VKR control')
reader=create_user(private/'reader.json')
login(writer)
call('PUT',space+'/add-user',json={'login':reader['login']})
params={'method':'POST','uri':'http://receiver:8090/'+ws,'authorization':secrets.token_hex(24)}
hook=call('POST',space+'/webhooks',json={'name':'R1','active':True,'appName':'SIMPLEWEBHOOK',
    'parameters':[{'name':k,'value':v} for k,v in params.items()]}).json()
assert hook['active']
call('POST',space+'/tags',json={'label':'catalog'})
call('PUT',space+'/users/'+reader['login']+'/tag-subscriptions/catalog',
     json=dict(tag='catalog',onIterationChange=True,onStateChange=True))
call('PUT',space+'/user-access',json={'login':reader['login'],'membership':'READ_ONLY'})
files=home/'fixtures'
step=home.parent/'step'/'fixtures'/'NA-100.step'
def fixtures(rev):
    return [step,files/'NA-100.dxf',files/('NA-100-'+rev+'.pdf')]
def check(rev,flow):
    current=call('GET',part+rev).json()
    print('stage',rev,current['status'],bool(current.get('checkOutUser')))
    if not current.get('checkOutUser'):
        current=call('PUT',part+rev+'/checkout').json()
    item=current['partIterations'][-1]
    it=str(item['iteration'])
    attrs=[dict(name=name,type='NUMBER',value=str(value)) for name,value in [('length_mm',770),('width_mm',320),('height_mm',390),('flow_m3_h',flow)]]
    endpoint=part+rev+'/iterations/'+it
    attrs.append(dict(name='passport_file',type='TEXT',value='NA-100-'+rev+'.pdf'))
    call('PUT',endpoint,json=dict(instanceAttributes=attrs,iterationNote='VKR '+rev,components=[],linkedDocuments=[]))
    folder='/files/'+ws+'/parts/NA-100/'+rev+'/'+it+'/attachedfiles'
    old=[x['name'] for x in item.get('attachedFiles',[])]
    print('inherited',old)

    upload=[('upload',(f.name,f.read_bytes(),'application/octet-stream')) for f in fixtures(rev) if f.name not in old]
    call('POST',folder,files=upload)
    call('PUT',part+rev+'/tags',json={'tags':[{'label':'catalog'}]})
    time.sleep(2)
    current=call('PUT',part+rev+'/checkin').json()
    time.sleep(2)
    if rev=='B':
        assert current['status']=='WIP'
        changes.append(dict(transition='B before release',status=current['status']))
        assert call('GET',part+'A').json()['status']=='RELEASED'
        print('A released, B',current['status'])
    released=call('PUT',part+rev+'/release').json()
    print('released',released['status'])
    time.sleep(3)
    assert released['status']=='RELEASED'
def read(rev,flow):
    a=call('GET',part+rev).json()
    assert a['status']=='RELEASED' and a['version']==rev
    it=a['partIterations'][-1]
    values={x['name']:float(x['value']) for x in it['instanceAttributes'] if x['type']=='NUMBER'}
    assert values==dict(length_mm=770,width_mm=320,height_mm=390,flow_m3_h=flow)
    names={x['name']:x for x in it['attachedFiles']}
    passport=next(x['value'] for x in it['instanceAttributes'] if x['name']=='passport_file')
    assert passport=='NA-100-'+rev+'.pdf'
    allowed=[step,files/'NA-100.dxf',files/passport]
    assert all(f.name in names for f in allowed)
    excluded=sorted(set(names)-{f.name for f in allowed})
    recovered={}
    for file in allowed:
        full=names[file.name]['fullName']
        base=ws+'/parts/NA-100/'+rev+'/'+str(it['iteration'])+'/'
        assert full in (base+'attachedfiles/'+file.name,base+file.name),full
        data=call('GET','/files/'+full).content
        assert data==file.read_bytes(),file.name
        recovered[file.name]={'fullName':full,'sha256':sha256(data).hexdigest(),'bytes':len(data)}
    return dict(version=rev,status=a['status'],iteration=it['iteration'],attrs=values,passport=passport,excluded=excluded,files=recovered)
call('POST',space+'/parts',json=creation)
check('A',100)
login(reader)
member=call('GET',space+'/memberships/users/me').json()
assert member['readOnly']
first=read('A',100)
guest=requests.Session()
guest.trust_env=False
anonymous=guest.get(api+'/files/'+first['files'][step.name]['fullName'],timeout=10)
guest_status=anonymous.status_code
assert b'ISO-10303-21' not in anonymous.content
print('Anonymous STEP',guest_status)
assert guest_status in (401,403) or (guest_status==400 and 'link may have expired' in anonymous.text)
login(writer)
call('PUT',part+'A/newVersion',json=dict(creation,description='VKR B'))
check('B',105)
login(reader)
second=read('B',105)
old=read('A',100)
assert first==old
print('Workspace',ws)
assert second['excluded']==['NA-100-A.pdf']
result=dict(utc=datetime.now(timezone.utc).isoformat(),api=api,workspace=ws,part='NA-100',anonymousStep=guest_status,readerAdmin=False,readerReadOnly=member.get('readOnly'),revisions=[first,second],oldRereadEqual=True,operations=changes)
(private/'result.json').write_text(json.dumps(result,indent=2)+'\n')
print('OK: two released revisions, old revision unchanged, files match.')
