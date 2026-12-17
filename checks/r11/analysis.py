"""Recompute the R11 report using only raw JSON, the schedule and the frozen validator.
Python 3.10+. No DB, credentials, network or running application needed.
"""
import argparse,json,hashlib,math,random,sys
from pathlib import Path
from statistics import median,mean,stdev
from collections import Counter,defaultdict
from datetime import datetime
from itertools import product
from fixtures import row,code,digest,GLB
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'engineering'))
from e2 import MODES,make_plan,analyse,require,quantile
SIZES=(10,100,1000)
def load(f):return json.loads(f.read_text(encoding='utf-8-sig'))
def dump(f,x):f.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf8')
def distribution(v):
    return dict(n=len(v),median=median(v),p95=quantile(v,.95),min=min(v),max=max(v),mean=mean(v))
def ci(v,seed=20261217):
    rng=random.Random(seed)
    sample=[median(rng.choices(v,k=len(v))) for _ in range(2000)]
    return [quantile(sample,.025),quantile(sample,.975)]
def costs(calls):
    return dict(requests=sum(c['requests'] for c in calls),sourceBytes=sum(c['sourceBytes'] for c in calls),
                zipBytes=sum(c.get('zipBytes',0) for c in calls),signalBytes=sum(c.get('signalBytes',0) for c in calls))
def times(r,stage):
    return [e['t'] for e in r['events'] if e['type']==stage]
def resources(r):
    c=r['process']; samples=r['processSamples']
    require(len(samples)==c['samples']>0 and c['rssPeak']==max(x[1] for x in samples),'resource samples')
    cpu={}
    for stamp,rss,u in samples:cpu.update(u)
    require(abs(sum(x-samples[0][2].get(k,0) for k,x in cpu.items())-c['cpuMs'])<.01,'cpu')
    return dict(cpuMs=c['cpuMs'],rssMiB=c['rssPeak']/2**20,**costs(r['calls']))
def numeric(rows,fields):return {f:median([r[f] for r in rows]) for f in fields}
def scans(d,group):
    for f in sorted((d/group).glob('*.json')):
        r=load(f)
        require(r['runId']==f.stem and r['series']==group and r['status']=='ok',(f.name,r.get('error')))
        yield r
def inputs(d):
    frozen=load(d/'protocol.json')
    config=frozen['experiment']
    for k,sha in config['scripts'].items():
        path=(ROOT.parent/'engineering' if k=='e2.py' else ROOT)/k
        # Git checkouts with autocrlf must use the original LF source for verification.
        data=path.read_bytes()
        require(digest(data)==sha or (path.suffix in ('.py','.cjs') and digest(data.replace(b'\r\n',b'\n'))==sha),('frozen file',k))
    require(load(d/'hardware.json')==frozen['host'],'host metadata')
    catalog={}
    for n in SIZES:
        f=d/'fixtures'/('catalog-%d.json'%n)
        sha=digest(f.read_bytes())
        require(sha==config['catalogs'][str(n)],('catalog hash',n))
        src=load(f);seen=set();size=0
        require(src['size']==n and len(src['records'])==n and src['seed']==20261217,'catalog header')
        for i in range(1,n+1):
            for ver in ('A','B'):
                record,blobs=row(i,ver)
                require(src['records'][code(i)][ver]==record,('reference',code(i),ver))
                if ver=='A':
                    for name,data in blobs.values():seen.add(digest(data));size+=len(data)
        catalog[str(n)]=dict(products=n,sha=sha,inputBytes=size,uniqueFiles=len(seen))
    return frozen,catalog
def read_primary(d,catalog,group):
    for r in scans(d,group):
        n=r['size'];label=r['runId']
        require(catalog[str(n)]['sha']==r['fixtureSha256'],label)
        require(all(c['state']=='DONE' and c['mode']==r['mode'] for c in r['calls']),label)
        require(all(a['products']==n==a['bindings'] for a in r['checks']),label)
        yield r
def check_e1(d,cat):
    runs=[];starts=[]
    for r in read_primary(d,cat,'E1'):
        n=r['size'];label=r['runId'];[call]=r['calls'];[audit]=r['checks']
        require(audit['revisions']==n and audit['distinctVerifiedHashes']==2*n+3,label)
        ready=[e for e in r['events'] if e['type']=='ready']
        require(len(ready)==n and len({e['code'] for e in ready})==n and all(e['revision']=='A' and not e['duplicate'] for e in ready),label)
        require(sum(not e['reused'] for e in ready)==1 and len(times(r,'converted'))==1,label)
        require(call['lastReadyMs']==r['readyMs']==max(e['t'] for e in ready),label)
        runs.append(dict(mode=r['mode'],size=n,repeat=r['repeat'],readyMs=r['readyMs'],
                     fullMs=call['doneMs'],exportMs=call.get('exportEndMs',0)-call['startMs'] if 'exportEndMs' in call else 0,
                     acceptanceMs=call['acceptedMs']-call.get('exportEndMs',call['startMs']),
                     afterAcceptMs=r['readyMs']-call['acceptedMs'],**resources(r)))
        starts.append((r['at'],r['ended'],label))
    require(Counter((r['mode'],r['size'],r['repeat']) for r in runs)==Counter(product(MODES,SIZES,range(1,11))),'E1 matrix')
    summary=[]
    for n,m in product(SIZES,MODES):
        group=[r for r in runs if r['size']==n and r['mode']==m]
        v=[r['readyMs'] for r in group]
        summary.append(dict(size=n,mode=m,time=distribution(v),ciMedian=ci(v),sdMs=stdev(v),
             **numeric(group,['fullMs','cpuMs','rssMiB','requests','sourceBytes','zipBytes','exportMs','acceptanceMs','afterAcceptMs'])))
    return dict(rows=runs,groups=summary),starts
def check_e2(d,cat):
    schedule=load(d/'E2-plan.json')
    require(schedule==make_plan(20261217,'plan'),'E2 schedule drift')
    sessions=[];ledger=[];starts=[];workspaces=set()
    for r in read_primary(d,cat,'E2'):
        name=r['runId'];n=r['repeat'];mode=r['mode'];changes=r['changes']
        workspaces.add(r['workspace'])
        require(r['size']==100 and r['observedUntilMs']>=300000 and r['window']==300,name)
        require(r['planId']==schedule['id'] and r['interval']==(300 if mode=='A3' else 60),name)
        require([(c['item'],c['plannedMs']) for c in changes]==[(x['item'],x['offsetMs']) for x in schedule['sessions'][n-1]['changes']],name)
        require(r['checks'][0]['revisions']==100 and len(r['checks'])>=2,name)
        require(r['checks'][1]['revisions']==100+sum(c['readyMs'] is not None for c in changes),name)
        require(len(r['calls'])==(20 if mode=='A3' else 4) and all(c['startMs']<300000 for c in r['calls']),name)
        require(r['boundary']['startMs']>=300000 and r['boundary']['state']=='DONE',name)
        require(r['checks'][-1]['revisions']==120 and r['checks'][-1]['distinctVerifiedHashes']==223,name)
        if mode=='A3':
            require(r['removed'] and all(c['trigger']=='event' and not c['duplicate'] for c in r['calls']),name)
        else:require([c['scheduledMs'] for c in r['calls']]==[60000,120000,180000,240000],name)
        issued={c['item']:c for c in changes};matched=0
        for c in changes:
            k=c['code']
            require(code(c['item'])==k and c['revision']=='B' and c['sourceMs']<=c['ackMs'],name)
            [e]=[v for v in r['events'] if v['type']=='release' and v['code']==k]
            require((c['sourceMs'],c['ackMs'])==(e['startMs'],e['ackMs']),name)
            candidates=[e for e in r['events'] if e['type']=='ready' and e['code']==k and e['revision']=='B'
                           and e['job']!=r['boundary']['job'] and not e['duplicate']]
            if c['readyMs'] is None:require(not candidates,name)
            else:
                [e]=candidates
                require(e['reused'] and e['t']==c['readyMs'] and e['job']==c['job'],name)
                require(c['sourceMs']<=c['detectedMs']<=c['filesMs']<=c['readyMs'],name)
                if c['correct'] and c['readyMs']<=300000:matched+=1
            ledger.append(dict(planId=r['planId'],fixtureSha256=r['fixtureSha256'],mode=mode,session=n,
                         observedUntilMs=r['observedUntilMs'],**c))
        require(matched==r['withinWindow'],name)
        # Label whether a scan actually found a new revision. For A3 the absent
        # fourth pass is offset by a separately measured full boundary scan.
        fresh={e['job'] for e in r['events'] if e['type']=='ready' and not e['duplicate']}
        ids={c['job'] for c in r['calls'] if c['job'] in fresh}
        active=[c for c in r['calls'] if c['job'] in ids]
        idle=[c for c in r['calls'] if c['job'] not in ids]
        sessions.append(dict(mode=mode,session=n,ok=matched,**resources(r),
                          active=costs(active),idle=costs(idle),activeCount=len(active),idleCount=len(idle),
                          boundary=costs([r['boundary']]),boundaryMs=r['boundary']['lastReadyMs']-r['boundary']['startMs']))
        starts.append((r['at'],r['ended'],name))
    return schedule,ledger,sessions,starts,workspaces

def summary2(d,e2):
    schedule,ledger,sessions,starts,workspaces=e2
    require(len(sessions)==len(workspaces)==30,'E2 run matrix')
    require(ledger==[json.loads(s) for s in (d/'E2-observations.ndjson').read_text(encoding='utf8').splitlines() if s.strip()],'discrepancy between worker logs and ledger')
    k=analyse(schedule,ledger)
    require(k==load(d/'K16.json'),'K16 mismatch')
    groups=[];byEvent=[]
    for m in MODES:
        s=[v for v in sessions if v['mode']==m]
        records=[x for x in ledger if x['mode']==m]
        good=[x for x in records if x['correct'] and x['readyMs'] is not None and x['readyMs']<=300000]
        delays=[x['readyMs']-x['sourceMs'] for x in good]
        lower=[x['readyMs']-x['ackMs'] for x in good]
        stats=k['methods'][m]
        require(len(good)==stats['completed'] and sorted(delays)[math.ceil(.95*len(good))-1]==stats['p95Ms'],'order statistic')
        require(stats['meetsP1']==(len(good)==200 and sorted(delays)[189]<=120000),'K16 independent pass')
        phases=[mean(x[b]-x[a] for x in good) for a,b in (('sourceMs','detectedMs'),('detectedMs','filesMs'),('filesMs','readyMs'))]
        require(abs(sum(phases)-mean(delays))<.001,'stages do not sum')
        for x in records:
            byEvent.append(dict(mode=m,session=x['session'],code=x['code'],plannedMs=x['plannedMs'],sourceMs=x['sourceMs'],
                         latencyMs=x['readyMs']-x['sourceMs'] if x in good else None))
        groups.append(dict(mode=m,time=distribution(delays),stats=stats,p95AckMs=quantile(lower,.95),meanStagesMs=phases,
            networkMs=distribution([x['ackMs']-x['sourceMs'] for x in records]),
            launchJitterMs=max(abs(x['sourceMs']-x['plannedMs']) for x in records),
            **numeric(s,['cpuMs','rssMiB','requests','sourceBytes','zipBytes','signalBytes','boundaryMs']),
            **{label:numeric([x[label] for x in s],['requests','sourceBytes','signalBytes','zipBytes']) for label in ('boundary','active','idle')},
            **{a:sum(x[a] for x in s) for a in ['activeCount','idleCount']}))
    # Paired contrasts preserve the common schedule and session dependence.
    sample=random.Random(20261217)
    blocks={(m,n):[x['latencyMs'] for x in byEvent if x['mode']==m and x['session']==n and x['latencyMs'] is not None]
            for m in MODES for n in range(1,11)}
    diffs=defaultdict(list)
    for _ in range(2000):
        sel=sample.choices(range(1,11),k=10)
        estimates={m:quantile([v for n in sel for v in blocks[m,n]],.95) for m in MODES}
        for left,right in (('A1','A2'),('A2','A3'),('A1','A3')):
            diffs[left+'-'+right].append(estimates[left]-estimates[right])
    contrasts={k:[quantile(v,.025),quantile(v,.975)] for k,v in diffs.items()}
    return dict(groups=groups,rows=sessions,delays=byEvent,pairedP95DifferencesMs=contrasts),starts
def recovery(d):
    rows=[]
    for r in scans(d,'E3'):
        name=r['runId'];mode=r['mode'];typ=r['fault'];first=r['calls'][0]
        require(r['retained'] and r['before']['RN-0001']['version']=='A.1' and r['after']['RN-0001']['version']=='B.1',name)
        b=r['before']['RN-0001']['hashes'];a=r['after']['RN-0001']['hashes']
        require(len(b)==len(a)==4 and {k for k in b if b[k]!=a[k]}=={'passport'},name)
        require(r['calls'][-1]['state']=='DONE' and r['recoveredMs']<=r['approvedMs']<=r['visibleMs'],name)
        require(abs(r['recoveredMs']-r['restoredMs']-r['recoveryMs'])<.001 and r['recoveryMs']>0,name)
        if typ=='worker':
            require(first['attempts']==2 and len(r['calls'])==1 and r['restartCommandMs']-r['stoppedMs']>=164999,name)
        else:
            require(first['state']=='FAILED' and len(r['calls'])==2,name)
            if mode=='A1':require(first['http']==422,name)
            else:require(first['error']==('CONNECTION' if typ=='source' else 'HTTP_404'),name)
        rows.append(dict(mode=mode,kind=typ,repeat=r['repeat'],recoveryMs=r['recoveryMs'],totalMs=r['recoveredMs'],
                    publishMs=r['visibleMs']-r['approvedMs'],downMs=r['restoredMs']-r['stoppedMs'] if typ=='worker' else None))
    require(Counter((v['mode'],v['kind'],v['repeat']) for v in rows)==Counter(product(MODES,('source','file','worker'),range(1,6))),'E3 matrix')
    groups=[]
    for kind,m in product(('source','file','worker'),MODES):
        g=[x for x in rows if x['kind']==kind and x['mode']==m]
        groups.append(dict(mode=m,kind=kind,time=distribution([x['recoveryMs'] for x in g]),full=distribution([x['totalMs'] for x in g]),
                      downMs=median(v['downMs'] for v in g) if kind=='worker' else None))
    return dict(rows=rows,groups=groups)
def special(d):
    [s]=list(scans(d,'E4'))
    require(s['retained'] and s['removed'] and len(s['before'])==4,'E4 old publication')
    a,b=s['beforeReconcile'],s['afterReconcile']
    require(s['calls'][0]['job']==s['calls'][1]['job'] and s['calls'][1]['duplicate'] and a[code(1)]==['A','B'],'duplicate')
    require(a[code(2)]==b[code(2)]==['A','C'] and a[code(4)][-1]==b[code(4)][-1]=='D','order')
    require(a[code(3)]==['A'] and b[code(3)]==['A','B'],'recovery')
    return dict(ms=s['droppedRecoveryMs'],burst=a[code(4)],startedMs=s['calls'][-1]['startMs'])
def sensitivity(d):
    rows=[]
    for r in scans(d,'E5'):
        mode=r['mode'];interval=r['interval']
        require(r['retained'] and len(r['calls'])==300//interval,r['runId'])
        require((mode=='A3')==bool(times(r,'dropped')),r['runId'])
        require(all(c['state']=='DONE' for c in r['calls']),r['runId'])
        rows.append(dict(mode=mode,interval=interval,delayMs=r['delayMs'],calls=len(r['calls']),**costs(r['calls']),
           offsetMs=r['changes'][0]['sourceMs'],maxSlipMs=max(c['startMs']-c['scheduledMs'] for c in r['calls'])))
    require(sorted((v['mode'],v['interval']) for v in rows)==[('A2',15),('A2',60),('A2',300),('A3',60),('A3',300)],'E5 matrix')
    return sorted(rows,key=lambda v:(v['mode'],v['interval']))
def cad(d):
    e0=load(d/'E0.json')
    require(e0['A1']['records']==e0['A2']['records']==e0['A3']['records'],'E0 equality')
    reference=e0['A1']['records'];require(len(reference)==3,'E0 size')
    original=load(d/'E6-converter.json')
    require(len(original)==15 and len({x['profile'] for x in original})==1,'E6 converter matrix')
    reuse=[];live=None
    for r in scans(d,'E6'):
        if 'samples' in r:
            require(len(r['checks'])==2 and all(c['records']==reference for c in r['checks']),'E0 repeated')
            require(len(times(r,'convert'))==3 and sum(x['cached'] for x in r['samples'])==3,'E6 cold and warm')
            reuse.extend(r['samples'])
        else:live=r
    require(len(reuse)==30,'E6 reuse matrix')
    models=[]
    for k in sorted(reference):
        v=[a for a in original if a['code']==k];ref=reference[k]
        require(len(ref['sha256'])==5 and len(ref['values'])==8 and sorted(a['run'] for a in v)==list(range(1,6)),'E6 counts')
        require(all(a['glb']==ref['sha256']['model'] and a['sha256']==ref['sha256']['step'] and a['errors']==a['warnings']==0 for a in v),'E6 hashes')
        require(all(max(abs(x-ref['values'][y][0]) for x,y in zip(a['dimensions'],('Длина','Ширина','Высота')))<=.5 for a in v),'E6 envelope')
        sv={warm:[a['stageMs'] for a in reuse if a['code']==k and a['cached']==warm] for warm in (False,True)}
        require(len(sv[False])==len(sv[True])==5,'E6 cache')
        models.append(dict(code=k,**numeric(v,['triangles','bytes','totalMs','conversionMs','readAndHashMs','maxRSSKiB']),
                           coldStage=distribution(sv[False]),warmStage=distribution(sv[True]),time=distribution([x['totalMs'] for x in v])))
    require(live is not None and len(times(live,'convert'))==1 and len(times(live,'ready'))==1,'E6 integration')
    history=live['concurrentReview']
    require(history['errors']==['STALE_PUBLICATION']*2 and len(set(history['history']))==4,'stale comparison was not rejected')
    prev=live['before'][code(1)];nxt=live['after'][code(1)];ref=live['replacement']
    require(prev['version']=='A.1' and nxt['version']=='B.1' and prev['hashes']['model']!=nxt['hashes']['model']==ref['glb'],'E6 guest')
    require(digest((d/'E6/RN-0001.glb').read_bytes())==ref['glb'],'E6 replacement binary')
    require(all(nxt['hashes'][k]==ref['files'][k]['sha256'] for k in ('image','passport','drawing')),'E6 files')
    t=live['changes'][0]['sourceMs']
    seq=[t,live['changes'][0]['ackMs'],times(live,'fetched')[0],times(live,'convert')[0],times(live,'converted')[0],
         times(live,'ready')[0],live['approveMs'],live['visibleMs']]
    require(sorted(seq)==seq and len(live['build'])>0,'E6 stages')
    return dict(models=models,stampsMs=[v-t for v in seq],stagesMs=[b-a for a,b in zip(seq,seq[1:])],
                previous=prev['hashes']['model'],current=nxt['hashes']['model'])
def compute(d):
    frozen,catalog=inputs(d)
    initial,t1=check_e1(d,catalog)
    updates,t2=summary2(d,check_e2(d,catalog))
    timeline=sorted(t1+t2)
    for prev,nxt in zip(timeline,timeline[1:]):require(prev[1]<=nxt[0],('overlap',prev[2],nxt[2]))
    require([k for _,_,k in sorted(t2)]==[f"e2-{s['session']:02}-{m}" for s in make_plan(20261217,'plan')['sessions'] for m in s['order']],'mode order')
    return dict(protocol=frozen['commit'],host=frozen['host'],catalog=catalog,
         E1=initial,E2=updates,E3=recovery(d),E4=special(d),E5=sensitivity(d),E6=cad(d))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('data',type=Path)
    p.add_argument('result',type=Path)
    args=p.parse_args()
    summary=compute(args.data)
    dump(args.result,summary)
    for m in summary['E2']['groups']:
        print(m['mode'],m['stats']['completed'],'p95 ms',round(m['stats']['p95Ms'],3),'K16',m['stats']['meetsP1'])
