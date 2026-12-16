"""Add an isolated A.1 vs B.1 demonstration to a test employee's existing account."""
import scenario as x
from pathlib import Path
import json
import secrets

state = x.work / 'comparison.json'
if state.exists():
    demo = json.loads(state.read_text())
else:
    address = 'review-' + secrets.token_hex(4)
    site = x.api('POST', '/user-sites/create', json={
        'site_name': 'Проверка выпуска NA-100', 'site_address': address
    }).json()
    demo = dict(site=site['id'], slug=address)
    state.write_text(json.dumps(demo))
x.prefix = '/engineering/sites/' + str(demo['site'])
x.pub = '/engineering/public/' + demo['slug']
x.call('/pdm', x.pdm)
if not x.public():
    result = x.run({'code': 'NA-100', 'release': 'A'})
    x.approve(result['result'][0]['id'])
[old] = x.public()
assert old['version'] == 'A.1', 'Use a fresh comparison site after publishing B.1'
files = x.all_files([old])
job = x.run({'code': 'NA-100', 'release': 'B'})
assert job['result'][0]['reused']
assert 'CONVERT' not in [e['stage'] for e in job['trace']]
[product] = x.call('').json()['products']
r = next(v for v in product['revisions'] if v['version'] == 'B.1')
assert r['state'] == 'READY'
changed = [f['name'] for f in r['files'] if not f['unchanged']]
assert changed == ['NA-100-B.pdf']
assert x.public() == [old] and x.all_files(x.public()) == files
x.api('GET', x.pub + '/files/' + str(r['revisionId']) + '/passport', client=x.guest, expected=(404,))
x.log('K9/K12-review', site=demo['site'], job=job['id'], published=old['version'],
      candidate=r['version'], changed=changed, reused=True, verifiedFiles=len(files))
