"""Await one real test relay. Publish the three pre-created WIP releases on the disposable PDM."""
from pathlib import Path
import json,requests,os,time,sys
root=Path(os.environ['CH4_DIR'])
config=json.loads((root/'pdm.json').read_text())
file=root/'bridge.log'
for _ in range(120):
    if file.exists() and 'BRIDGE_READY '+config['space'] in file.read_text(errors='ignore') and 'EXTENSION_REMOVED' not in file.read_text(errors='ignore'):break
    time.sleep(.5)
else:raise RuntimeError('Relay readiness not confirmed')
s=requests.Session();s.trust_env=False
api='http://127.0.0.1:18001/docdoku-plm-server-rest/api'
auth=s.post(api+'/auth/login',json=json.loads((Path(os.environ['PLM_PROBE_DIR'])/'writer.json').read_text()),timeout=15)
s.headers['Authorization']='Bearer '+auth.headers['jwt']
for code in ['NA-100','NA-160','NA-250']:
    url=api+'/workspaces/'+config['space']+'/parts/'+code+'-B'
    r=s.get(url,timeout=30);r.raise_for_status()
    assert r.json()['status']=='WIP'
    t=time.time_ns()
    r=s.put(url+'/release',timeout=30)
    end=time.time_ns()
    assert r.ok and r.json()['status']=='RELEASED'
    print(code,'B',t,end,flush=True)
    time.sleep(2)
