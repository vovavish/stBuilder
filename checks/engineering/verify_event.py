"""Observe actual scheduled reconciliation. Never trigger it from this probe."""
from scenario import *
for job_id in [int(x['id']) for x in call('').json()['runs'] if x['mode']=='A3']:
    wait(dict(id=job_id))
def state():
    return {p['code']:{r['version']:r['state'] for r in p['revisions']} for p in call('').json()['products']}
st=state()
assert st['NA-100'].get('B.1')=='READY' and st['NA-160'].get('B.1')=='READY'
assert 'B.1' not in st['NA-250']
assert all(p['version']=='A.1' for p in public())
log('Before scheduled check',products=st)
for _ in range(110):
    if state()['NA-250'].get('B.1')=='READY':break
    time.sleep(3)
after=state()
assert after['NA-250'].get('B.1')=='READY' and all(p['version']=='A.1' for p in public())
report=wait(call('').json()['runs'][0])
assert report['mode']=='A3' and report['request']['trigger']=='reconcile'
assert all(x['reused'] for x in report['result'])
assert not next(x for x in report['result'] if x['code']=='NA-250')['duplicate']
log('K7',products=after,recovered='NA-250',job=report['id'])
schedule('MANUAL')
