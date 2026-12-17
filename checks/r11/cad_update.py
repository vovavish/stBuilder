"""E6. Live STEP change using the load-test envelope and the separate R2 NA-100 CAD fixture."""
from events import *
from seed import create_set
from fixtures import row,pdf
from series import check,measuring
import shutil

def prepare(key):
    create_set(key,10,[],2)
    space=read(private/(key+'.json'))['space']
    w=session();k=code(1)
    rowB,files=row(1,'B')
    geom=(ROOT.parent/'step/fixtures/NA-100.step').read_bytes()
    temp=home/'cad'/'replacement'
    temp.mkdir(exist_ok=True,parents=True)
    (temp/(k+'.step')).write_bytes(geom)
    ref=subprocess.run(['node',str(home/'checks/step/convert.mjs'),str(temp/(k+'.step')),str(temp)],capture_output=True,check=True)
    glb=json.loads(ref.stdout.splitlines()[-1])
    rowB['glb']=glb['glbSha256']
    rowB['fields']['height_mm']=390;rowB['values']['Высота'][0]=390
    rowB['fields'].update(flow_m3_h=105,head_m=32,mass_g=72000,power_kw=7.5)
    for field,f in [('Подача',105),('Масса',72),('Напор',32),('Мощность',7.5)]:rowB['values'][field][0]=f
    files['step']=(k+'.step',geom)
    drawing=(ROOT.parent/'pdm/fixtures/NA-100.dxf').read_bytes().replace(b'NA-100',k.encode())
    files['drawing']=(k+'.dxf',drawing)
    files['passport']=(k+'-B.pdf',pdf(['ENGINEERING CATALOG  /  CAD CHANGE',k+'   RELEASE B.1','Envelope: 770 x 320 x 390 mm','Flow: 105 m3/h','Head: 32 m','Power: 7.5 kW','Mass: 72 kg','Casing: cast iron']))
    files['image']=(k+'.png',(ROOT.parents[1]/'docs/chapter-4-evidence/R2/NA-100-Three.png').read_bytes())
    rowB['files']={r:dict(name=n,bytes=len(blob),sha256=digest(blob)) for r,(n,blob) in files.items()}
    path=f'/workspaces/{space}/parts/{k}-'
    data=dict(number=k,name=rowB['title'],standardPart=False,description='R11 replacement STEP')
    res=w.get(base+path+'B',timeout=15)
    if res.status_code!=200:call(w,'PUT',path+'A/newVersion',json=data)
    cur=call(w,'GET',path+'B').json()
    require(cur['status']!='RELEASED','Need a fresh workspace')
    if not cur.get('checkOutUser'):cur=call(w,'PUT',path+'B/checkout').json()
    it=cur['partIterations'][-1];require(it['iteration']==1,'iteration')
    # Resolve inherited duplicates only by explicit PDM paths, never list order.
    for role,(name,_) in files.items():
        rowB['fields'][role+'_path']=f'{space}/parts/{k}/B/1/attachedfiles/{name}'
    attrs=[dict(name=n,type='TEXT' if isinstance(v,str) else 'NUMBER',value=str(v)) for n,v in rowB['fields'].items()]
    call(w,'PUT',path+'B/iterations/1',json=dict(instanceAttributes=attrs,iterationNote='R11 changed CAD',components=[],linkedDocuments=[]))
    folder=f'/files/{space}/parts/{k}/B/1/attachedfiles'
    known={f['fullName'] for f in it['attachedFiles']}
    to_send=[('upload',(n,raw,'application/octet-stream')) for role,(n,raw) in files.items() if rowB['fields'][role+'_path'] not in known]
    print('inherited',[f['name'] for f in it['attachedFiles']],flush=True)
    if to_send:call(w,'POST',folder,files=to_send)
    current=call(w,'GET',path+'B').json()['partIterations'][-1]
    for role,(n,data) in files.items():
        [item]=[f for f in current['attachedFiles'] if f['name']==n and f['fullName']==rowB['fields'][role+'_path']]
        require(call(w,'GET','/files/'+item['fullName']).content==data,('uploaded',role))
    call(w,'PUT',path+'B/checkin')
    write(private/(key+'-B.json'),rowB)
    return rowB

def run(key='e6-change'):
    check()
    # Only this ancillary run uses the path-aware build. The E1/E2 binaries stay frozen.
    cad=home/'cad-app'
    os.environ['R11_HOME']=str(cad)
    f=private/(key+'-B.json')
    reference=read(f) if f.exists() else prepare(key)
    t=Trial(key,'e6-real-step','A2','E6')
    t.info['build']={p.name:digest(p.read_bytes()) for p in (cad/'st_builder_backend/dist/engineering').glob('*.js')}
    t.refs[code(1)]['B']=reference
    try:
        t.start();t.request()
        original=t.verify()
        t.approve(original[code(1),'A'])
        before=t.guest()
        def actual():
            p=next(v for v in t.http(t.prefix).json()['products'] if v['code']==code(1))
            return p['publicationId']
        def publish(revision,expected,action='publish',should_reject=False):
            url=t.url+t.prefix+'/revisions/'+str(revision['revisionId'])+'/'+action
            res=t.client.post(url,json={'expectedPublicationId':expected},timeout=20)
            if should_reject:
                require(res.status_code==422 and res.json()['code']=='STALE_PUBLICATION','must reject stale comparison')
                return res.json()['code']
            require(res.ok,('switch',res.status_code));return res.json()['id']
        old_id=actual()
        require(isinstance(old_id,int) and old_id>0,'no active history')
        w=session()
        t.begin()
        issue(t,w,1)
        job=t.request(selection={'code':code(1)})
        require(len(job['result'])==1 and not job['result'][0]['reused'],'must convert')
        data=t.verify({code(1)})
        require(before==t.guest(),'previous revision not preserved')
        a,b=data[code(1),'A'],data[code(1),'B']
        t.info['approveMs']=t.stamp();new_id=publish(b,old_id)
        after=t.guest();t.info['visibleMs']=t.stamp()
        t.end()
        require(after[code(1)]['hashes']['model']==reference['glb']!=before[code(1)]['hashes']['model'],'GLB not switched')
        require(after[code(1)]['version']=='B.1','version')
        t.info.update(before=before,after=after,replacement=reference)
        # Extra regression outside the timed route. A -> B -> A must still
        # invalidate a comparison made before the first switch.
        require(new_id==actual()!=old_id,'history entry')
        stale=publish(a,old_id,'restore',True)
        require(actual()==new_id and t.guest()==after,'stale restore was accepted')
        fresh_id=publish(a,new_id,'restore')
        require(fresh_id!=old_id and actual()==fresh_id and t.guest()==before,'restore A')
        stale_again=publish(b,old_id,'restore',True)
        require(actual()==fresh_id and t.guest()==before,'ABA comparison')
        last=publish(b,fresh_id,'restore')
        require(actual()==last and t.guest()==after,'valid restore B')
        t.info['concurrentReview']=dict(history=[old_id,new_id,fresh_id,last],errors=[stale,stale_again],
                                        verifiedGuest=['A.1','B.1','B.1','A.1','A.1','B.1'])
        t.save()
        print('OK',t.name,t.info['visibleMs'],'ms',flush=True)
    except Exception as e:
        t.info['error']=str(e)[:220];t.save('failed');raise
    finally:t.close()
if __name__=='__main__':
    with measuring():run()
