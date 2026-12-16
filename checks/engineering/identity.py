"""On a fresh workspace seeded with --initial --same-title."""
from scenario import *
call('/pdm',pdm)
clock=lambda:datetime.now(timezone.utc)
a=clock()
job=call('/runs',{},expected=(202,)).json()
b=clock()
assert job['state']=='QUEUED'
r=wait(job)
start=next(v for v in r['trace'] if v['stage']=='CONVERT')
converted=[v for v in r['trace'] if v['stage']=='VALIDATE_GLB']
assert b<datetime.fromisoformat(start['at'].replace('Z','+00:00'))
assert len({v['pid'] for v in converted})==3
log('K18',job=r['id'],sent=a.isoformat(),received=b.isoformat(),convert=start['at'],pids=[v['pid'] for v in converted])
before=call('').json()['products']
assert len(before)==3 and len({p['revisions'][0]['title'] for p in before})==1
again=run({})
assert all(row['duplicate'] for row in again['result'])
assert call('').json()['products']==before
log('K2-identity',title=before[0]['revisions'][0]['title'],mapping={p['code']:p['id'] for p in before})
schedule('A2')
for n in range(60):
    tasks=[x for x in call('').json()['runs'] if x['id']>again['id']]
    if len(tasks)>=2:break
    time.sleep(2)
assert len(tasks)>=2
for j in tasks[:2]:
    rec=wait(j)
    assert rec['request']['trigger']=='poll' and len(rec['result'])==3
schedule('MANUAL')
log('K6-schedule',jobs=[q['id'] for q in tasks[:2]],interval=60)
