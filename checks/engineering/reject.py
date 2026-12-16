"""A faulty fixture is released only in the disposable workspace made with --broken."""
import scenario as x
x.call('/pdm',x.pdm)
raw=x.snapshot({'code':'NA-100','release':'A'})
logs=[x.upload(raw,'STEP'),x.run({'code':'NA-100','release':'A'},'STEP')]
x.schedule('A3',['NA-100'])
for _ in range(45):
    h=x.call('').json()['runs'][0]
    if h['mode']=='A3':break
    x.time.sleep(.3)
logs.append(x.wait(h,'STEP'))
x.schedule('MANUAL')
assert [r['mode'] for r in logs]==['A1','A2','A3']
assert len({next(p['input'] for p in r['trace'] if p['stage']=='CONVERT') for r in logs})==1
assert not x.public() and not x.call('').json()['products']
x.log('K17-invalid',modes=[r['mode'] for r in logs],published=0)
for n in ['160','250']:x.run({'code':'NA-'+n,'release':'A'},'STEP')
