"""Read-only guest probe. Capture from a running demo, then compare after restarting it."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
import requests

home = Path(os.environ['CH4_DIR'])
out = home / 'measurements'
cfg = json.loads((home/'client.json').read_text())
slug = cfg['slug']
s = requests.Session()
s.trust_env = False
api = 'http://127.0.0.1:3100'
address = 'http://127.0.0.1:3101/'
public = '/engineering/public/' + slug


def get(path):
    # The Windows DNS resolver may not synthesize *.localhost as Chrome does.
    host = {'Host': slug + '.localhost:3101'} if path.startswith(address) else {}
    r = s.get(path, timeout=12, headers=host, allow_redirects=False)
    r.raise_for_status()
    return r


def capture():
    items = get(api+public+'/catalog').json()['items']
    assert len(items) == 3
    files = {}
    for item in items:
        for f in item['files']:
            actual = sha256(get(api+f['url']).content).hexdigest()
            assert actual == f['sha256']
            files[item['code']+'/'+f['role']] = actual
    assert len(files) == 12
    pages = [get(address+p).status_code for p in ('','na-100')]
    assert pages == [200,200]
    quote = get(api+public+'/products/'+str(items[0]['productId'])+'/quote').json()
    return dict(utc=datetime.now(timezone.utc).isoformat(), pages=pages, files=files,
                revisions={r['code']:r['revisionId'] for r in items}, erp=quote['state'])


if __name__ == '__main__':
    name = sys.argv[1]
    assert name in ('before','after')
    item = capture()
    if name == 'after':
        before = json.loads((out/'before.json').read_text())
        assert item['utc']>before['utc']
        for k in ('pages','files','revisions'):
            assert item[k]==before[k],k
    (out/(name+'.json')).write_text(json.dumps(item,indent=2),encoding='utf8')
    print(name,item['utc'],item['pages'],len(item['files']),item['revisions'],item['erp'])
