"""Frozen R11 protocol. Run sequentially, preserving failed trials and raw per-session observations."""
from trial import *
from seed import make_plan
from events import change_session
from e2 import analyse
from contextlib import contextmanager
import itertools,platform,ctypes
PLAN=make_plan(20261217,'plan')
MODES=['A1','A2','A3']
def sha(f):return digest(f.read_bytes())
def config():
    files=[ROOT/f for f in ['observe.cjs','trial.py','events.py','series.py','seed.py','fixtures.py','RN-0001.step','RN-0001.glb']]
    files.append(ROOT.parent/'engineering/e2.py')
    engine=home/'st_builder_backend/dist/engineering'
    return dict(catalogs={k:sha(OUT/'fixtures'/('catalog-%s.json'%k)) for k in (10,100,1000)},
        scripts={f.name:sha(f) for f in files},core={f.name:sha(f) for f in sorted(engine.glob('*.js'))},
        e2Schedule=PLAN['id'],profile='synthetic pump series, 100 items, 20 releases in first 180 s, no induced failures',
        order='Sequential. Rotating order in the saved paired schedule. No simultaneous transport trials.',
        setup='One new DB from migrated template, empty store and one Node worker per run. No OS cache reset.',
        E1='10 x (10,100,1000) x (A1,A2,A3). First shared STEP converted once per run. A3 initial reconciliation.',
        E2='A.1 checked before t0. 60 s full ZIP via HTTP / 60 s full index + files / release signals. End at 300 s, separate boundary reconciliation.',
        clock='Python perf_counter for source request/ack, synchronous HTTP and observation of worker stdout after transaction commit. UTC for alignment.',
        profileMs=250,scope='RSS + CPU of Node process and sampled children including converters. Excludes DB, observer and WSL. CPU in ms.',
        integrity='All products, all revisions, 8 values and units, links and origins, source SHA-256, GLB, binary reread and publication gate.',
        exclusion='Keep all failures. No recoding missed changes as zero. Infrastructure interruption invalidates that whole session. Re-run from a new workspace with same seed only; retain invalid logs.',
        eligibility='Integrity and preserved publication required. Per mode, nearest-rank p95 <= 120000 ms and all 200 updates correct inside window. Costs compared later, no automatic winner.')
def freeze():
    require(not (OUT/'protocol.json').exists(),'already frozen')
    branch=subprocess.check_output(['git','-c','safe.directory='+ROOT.parents[1].as_posix(),'-C',str(ROOT.parents[1]),'rev-parse','HEAD']).decode().strip()
    before=read(OUT/'hardware.json')
    write(OUT/'protocol.json',dict(frozen=utc(),commit=branch,experiment=config(),host=before))
    write(OUT/'E2-plan.json',PLAN)
    print('Frozen',branch,PLAN['id'],flush=True)
def check():
    require(read(OUT/'protocol.json')['experiment']==json.loads(json.dumps(config())),'protocol drift')
    require(read(OUT/'E2-plan.json')==PLAN,'different seed')
def ledger():
    data=[]
    for f in sorted((OUT/'E2').glob('*.json')):
        record=read(f)
        require(record['status']=='ok' and record['planId']==PLAN['id'],f.name)
        for r in record['changes']:
            data.append(dict(planId=record['planId'],fixtureSha256=record['fixtureSha256'],
                mode=record['mode'],session=record['repeat'],observedUntilMs=record['observedUntilMs'],**r))
    (OUT/'E2-observations.ndjson').write_bytes(''.join(json.dumps(d,ensure_ascii=False)+'\n' for d in data).encode())
    if len(data)==600:write(OUT/'K16.json',analyse(PLAN,data))
    print(utc(),'E2 ledger',len(data),flush=True)
def series2():
    check()
    for s in PLAN['sessions']:
        n=s['session']
        for m in s['order']:
            name=f'e2-{n:02}-{m}'
            if (OUT/'E2'/(name+'.json')).exists():
                require(read(OUT/'E2'/(name+'.json'))['status']=='ok','inspect failed attempt '+name)
                continue
            check()
            print(utc(),'START',name,flush=True)
            change_session(name,name,m,n,s['changes'],300,300 if m=='A3' else 60,'E2',PLAN['id'])
            ledger()
    ledger()
def series1():
    check()
    for s in PLAN['sessions']:
        n=s['session']
        sizes=[10,100,1000]
        for size in sizes[(n-1)%3:]+sizes[:(n-1)%3]:
            for m in s['order']:
                name=f'e1-{n:02}-{size}-{m}'
                if (OUT/'E1'/(name+'.json')).exists():continue
                check()
                print(utc(),'START',name,flush=True)
                try:initial('e1-'+str(size),name,m,'E1',n)
                except Exception:
                    traceback.print_exc()
                    if not (OUT/'E1'/(name+'.json')).exists():raise
@contextmanager
def measuring():
    # Per-thread request, automatically released on exit. Does not change any system power plan.
    on=ctypes.windll.kernel32.SetThreadExecutionState
    on(0x80000001)
    try:yield
    finally:on(0x80000000)
if __name__=='__main__':
    with measuring():
        for part in sys.argv[1:]:
            if part=='freeze':freeze()
            elif part=='E2':series2()
            elif part=='E1':series1()
            elif part=='ledger':ledger()
            elif part=='wait':
                print(utc(),'Waiting for R11 seed validation',flush=True)
                for n in range(180):
                    if all((private/f'e2-{i:02}-{m}.ready').exists() for m in MODES for i in range(1,11)):break
                    time.sleep(10)
                else:raise RuntimeError('seed incomplete')
                time.sleep(20)
            else:raise ValueError(part)
