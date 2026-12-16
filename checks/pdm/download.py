"""Fetch the released STEP from the last probe with the read-only account."""
from pathlib import Path
from hashlib import sha256
import json,os,requests,re,sys
home=Path(__file__).resolve().parent
cache=Path(os.environ.get('PLM_PROBE_DIR',home/'.local'))
prev=json.loads((cache/'result.json').read_text())
api='http://127.0.0.1:18001/docdoku-plm-server-rest/api'
ws=prev['workspace']
assert re.fullmatch('VKR[0-9A-F]{8}',ws)
s=requests.Session()
s.trust_env=False
r=s.post(api+'/auth/login',json=json.loads((cache/'reader.json').read_text()),timeout=15)
r.raise_for_status()
s.headers['Authorization']='Bearer '+r.headers['jwt']
def fetch(path):
    r=s.get(api+path,timeout=20)
    r.raise_for_status()
    return r
assert fetch('/workspaces/'+ws+'/memberships/users/me').json()['readOnly']
part=fetch('/workspaces/'+ws+'/parts/NA-100-B').json()
assert (part['status'],part['number'],part['version'])==('RELEASED','NA-100','B')
it=part['partIterations'][-1]
path,=[f['fullName'] for f in it['attachedFiles'] if f['name']=='NA-100.step']
base=ws+'/parts/NA-100/B/'+str(it['iteration'])+'/'
assert path in (base+'NA-100.step',base+'attachedfiles/NA-100.step')
data=fetch('/files/'+path).content
digest=sha256(data).hexdigest()
assert digest==prev['revisions'][1]['files']['NA-100.step']['sha256']
target=cache/'download'/'NA-100.step'
target.parent.mkdir(exist_ok=True)
target.write_bytes(data)
print(json.dumps(dict(workspace=ws,revision='B',status=part['status'],fullName=path,bytes=len(data),sha256=digest)))
