"""E3. Damage is limited to the test adapter or a single dedicated child process."""
from events import *
from series import measuring,check,PLAN
from collections import deque

def prepare_event():
    data=private/'fault-signal.json'
    if not data.exists():
        t=Trial('faults','faults-source','A3','pilot')
        bridge=Bridge(t,13)
        issue(t,session(),1)
        stamp,event=bridge.next()
        bridge.finish()
        require(event['part']==code(1) and event['revision']=='B','wrong event')
        write(data,event)
    return read(data)

def baseline(mode,kind,n,series):
    name=f'{series.lower()}-{kind}-{n:02}-{mode}'
    t=Trial('faults',name,mode,series,n)
    t.info.update(fault=kind,unit='RN-0001',sourceSize=t.size)
    t.size=1
    t.info['size']=1
    t.refs={code(1):t.refs[code(1)]}
    t.start()
    r=t.request('A2',dict(code=code(1),release='A'))
    t.approve(t.verify()[code(1),'A'])
    t.before=t.guest()
    require(t.before[code(1)]['version']=='A.1' and len(t.before[code(1)]['hashes'])==4,'no baseline publication')
    t.info.update(before=t.before)
    t.zero=now();t.log.clear();t.calls.clear()
    t.info['t0utc']=utc()
    return t

def send(t,event):
    if t.mode=='A3':return signal(t,event,t.stamp())
    r=dict(startMs=t.stamp(),mode=t.mode,trigger='export' if t.mode=='A1' else 'poll')
    t.calls.append(r)
    if t.mode=='A1':
        try:
            z=t.http(t.prefix+'/export',dict(code=code(1),release='B'))
        except ValueError as exc:
            if '422' not in str(exc):raise
            r.update(state='FAILED',http=422,doneMs=t.stamp(),stage='export')
            return r
        r.update(exportBytes=int(z.headers['X-Source-Bytes']),exportRequests=int(z.headers['X-Source-Requests']),zipBytes=len(z.content))
        job=t.http(t.prefix+'/packages',files={'file':('v.zip',z.content,'application/zip')}).json()
    else:job=t.http(t.prefix+'/runs',dict(code=code(1))).json()
    r.update(job=job['id'],acceptedMs=t.stamp())
    return r

def confirm(t):
    state=t.verify({code(1)})
    r=state[code(1),'B']
    require(r['state']=='READY' and state[code(1),'A']['state']=='PUBLISHED','candidate status')
    require(t.before==t.guest(),'publication changed prematurely')
    t.info['recoveredMs']=next(x['t'] for x in t.log if x['type']=='ready' and x['revision']=='B' and not x['duplicate'])
    t.info['recoveryMs']=round(t.info['recoveredMs']-t.info['restoredMs'],3)
    t.info['approvedMs']=t.stamp();t.approve(r)
    after=t.guest();t.info.update(visibleMs=t.stamp(),after=after)
    require(after[code(1)]['version']=='B.1','not visible')
    before=t.before[code(1)]['hashes'];after=after[code(1)]['hashes']
    require([k for k in before if after[k]!=before[k]]==['passport'],'composition')
    t.info['retained']=True
    t.save()
    print(utc(),t.name,'OK',t.info['recoveryMs'],'ms',flush=True)

def fault(mode,kind,n,event,series='E3'):
    t=baseline(mode,kind,n,series)
    try:
        t.control('fault',fault=kind)
        a=send(t,event)
        if 'job' in a:
            report=t.collect(a,dict(id=a['job']))
            require(report['state']=='FAILED' and report['problem']['code']==('CONNECTION' if kind=='source' else 'HTTP_404'),'expected controlled fault')
        require(a['state']=='FAILED' and t.guest()==t.before,'baseline lost')
        require(len(t.verify())==1,'partial candidate')
        t.control('fault',fault='')
        t.info['restoredMs']=t.stamp()
        # Immediate operator retry. For A3 the event is already accounted for, so use a targeted reconciliation.
        t.request(selection={'code':code(1)})
        confirm(t)
    except Exception as e:
        t.info['error']=str(e)[:210];t.save('failed');raise
    finally:t.close()

def interrupt(mode,n,event,series='E3'):
    t=baseline(mode,'worker',n,series)
    try:
        t.control('fault',pause=True)
        a=send(t,event)
        t.await_event('paused',0,60)
        require(t.before==t.guest(),'before interruption')
        t.p.kill();t.p.wait()
        t.info['stoppedMs']=t.stamp()
        t.pending=a
        print(utc(),'Stopped isolated worker',t.name,flush=True)
        return t
    except Exception as e:
        t.info['error']=str(e)[:210];t.save('failed');t.close();raise

def recover(t,delay=165):
    try:
        wait_until(t.zero+t.info['stoppedMs']/1000+delay)
        t.info['restartCommandMs']=t.stamp()
        t.boot()
        t.info['restoredMs']=t.stamp()
        require(t.guest()==t.before,'lost after reboot')
        r=t.collect(t.pending,dict(id=t.pending['job']))
        require(r['state']=='DONE' and r['attempts']==2,'lease retry')
        confirm(t)
    except Exception as e:
        t.info['error']=str(e)[:220];t.save('failed');raise
    finally:t.close()

def run(pilot=False):
    check()
    event=prepare_event()
    if pilot:
        for m,k in [('A1','file'),('A2','source'),('A3','file')]:fault(m,k,0,event,'pilot')
        return
    waiting=deque()
    for s in PLAN['sessions'][:5]:
        for m in s['order']:
            name=f"e3-worker-{s['session']:02}-{m}"
            if (OUT/'E3'/(name+'.json')).exists():continue
            waiting.append(interrupt(m,s['session'],event))
    # Only timers overlap. Each paused process is dead and its DB is separate.
    # Resume in creation order. The automatic 180 s lease is not shortened.
    while waiting:recover(waiting.popleft())
    for s in PLAN['sessions'][:5]:
        for k in ['source','file']:
            for m in s['order']:
                name=f"e3-{k}-{s['session']:02}-{m}"
                if not (OUT/'E3'/(name+'.json')).exists():fault(m,k,s['session'],event)
if __name__=='__main__':
    with measuring():run('--pilot' in sys.argv)
