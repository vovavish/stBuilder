"""E4 and E5: real releases, reordering in the relay, and wall-clock sensitivity."""
from events import *
from seed import prepare
from series import check,measuring
from fixtures import row

def setup(key,name,mode,series):
    t=Trial(key,name,mode,series)
    t.start()
    t.request()
    current=t.verify()
    for i in [1,2,3,4]:
        t.approve(current[code(i),'A'])
    t.before=t.guest()
    require(len(t.before)==4,'published baseline')
    for i in [2,4]:
        for letter in ('C','D'):
            t.refs[code(i)][letter]=row(i,letter)[0]
    t.log.clear();t.calls.clear();t.info['before']=t.before
    return t

def capture(t,w,b,i,rev='B'):
    if rev!='B':prepare(w,t.space,i,rev,'hold')
    issue(t,w,i,rev)
    at,msg=b.next()
    require((msg['part'],msg['revision'])==(code(i),rev),'source order')
    t.record('signalReceived',code=code(i),revision=rev,receivedMs=at)
    return at,msg

def monitor(t):
    r=t.request()
    t.info['lastReconcile']={v['code']:v['version'] for v in r['result']}
def delay(t,deadline):
    target=t.zero+deadline
    wait_until(target)
    t.record('reconcileDue',periodS=deadline)
    monitor(t)

def ordered():
    t=setup('ordered','e4-order-burst-loss','A3','E4')
    try:
        b=Bridge(t,65);w=session()
        t.zero=now();t.info['t0utc']=utc()
        at,m=capture(t,w,b,1)
        first=signal(t,m,at);duplicate=signal(t,m,at)
        require(first['job']==duplicate['job'] and duplicate['duplicate'],'duplicate')
        t.collect(first,dict(id=first['job']))
        early=capture(t,w,b,2)
        later=capture(t,w,b,2,'C')
        for at,m in [later,early]:
            r=signal(t,m,at); t.collect(r,dict(id=r['job']))
        dropped=capture(t,w,b,3)
        t.record('dropped',code=code(3),revision='B')
        for v in ['B','C','D']:
            at,m=capture(t,w,b,4,v)
            signal(t,m,at)
        finish_signals(t)
        require(all(c['state'] in ['DONE','DUPLICATE'] for c in t.calls),'unexpected worker outcome')
        def versions():
            return {p['code']:sorted(r['version'][0] for r in p['revisions']) for p in t.http(t.prefix).json()['products']}
        a=versions()
        require(a[code(1)]==['A','B'] and a[code(2)]==['A','C'] and a[code(3)]==['A'],'order or loss')
        require(a[code(4)][-1]=='D' and len(a[code(4)])==len(set(a[code(4)])),'burst')
        t.info['beforeReconcile']=a
        t.verify(latest=a)
        require(t.guest()==t.before,'baseline before recovery')
        b.finish(75)
        delay(t,300)
        after=versions()
        require(after[code(3)]==['A','B'] and t.info['lastReconcile'][code(2)]=='C.1' and
                t.info['lastReconcile'][code(4)]=='D.1','reconcile')
        t.verify(latest=after)
        t.info['afterReconcile']=after
        require(t.guest()==t.before,'publication changed')
        recovery=next(r['t'] for r in t.log if r['type']=='ready' and r['code']==code(3) and not r['duplicate'])
        t.info['droppedRecoveryMs']=round(recovery-next(c['sourceMs'] for c in t.changes if c['item']==3),3)
        t.info['retained']=True;t.save();print(utc(),t.name,'OK',t.info['droppedRecoveryMs'],flush=True)
    except Exception as exc:
        t.info['error']=str(exc)[:180];t.save('failed');raise
    finally:t.close()

def start_sensitivity(period,mode):
    key=('timer-' if mode=='A2' else 'sweep-')+str(period)
    t=setup(key,'e5-'+key,mode,'E5')
    writer=session()
    b=Bridge(t,12) if mode=='A3' else None
    t.zero=now();t.info.update(interval=period,t0utc=utc())
    # The source changes just after the initial check. Offset is recorded, not imputed.
    wait_until(t.zero+2)
    if b:
        capture(t,writer,b,1)
        t.record('dropped',code=code(1),revision='B')
    else:issue(t,writer,1)
    t.br=b
    print(utc(),key,'release',flush=True)
    return t

def end_sensitivity(t):
    try:
        require(len(t.calls)==300//t.info['interval'],'incomplete interval series')
        t.info['lastCompletedMs']=t.stamp()
        state=t.verify({code(1)})
        require(t.guest()==t.before and state[code(1),'B']['state']=='READY','recovery')
        ready=next(e['t'] for e in t.log if e['type']=='ready' and e['code']==code(1) and not e['duplicate'])
        t.info['delayMs']=round(ready-t.changes[0]['sourceMs'],3)
        t.info['retained']=True
        t.save()
        print(utc(),t.name,'OK',t.info['delayMs'],flush=True)
    except Exception as e:
        t.info['error']=str(e)[:180];t.save('failed');raise
    finally:t.close()

def e5():
    waiting=[]
    for interval,mode in [(300,'A2'),(300,'A3'),(60,'A2'),(60,'A3'),(15,'A2')]:
        waiting.append(start_sensitivity(interval,mode))
    # Count real requests for every due tick (0,300], including cycles with no changes.
    # Only idle periods overlap. Each actual API pass finishes before the next begins.
    try:
        due=[(t.zero+s,s,t) for t in waiting for s in range(t.info['interval'],301,t.info['interval'])]
        for _,s,t in sorted(due,key=lambda v:v[0]):
            if not t.calls:
                if t.br:t.br.finish(18)
                require(t.guest()==t.before,'unexpected switch')
            delay(t,s)
            t.calls[-1]['scheduledMs']=s*1000
            if len(t.calls)==1:
                require(t.guest()==t.before,'premature publication')
                t.verify({code(1)})
            if s==300:
                end_sensitivity(t)
    finally:
        for t in waiting:
            if t.p.poll() is None:t.close()
if __name__=='__main__':
    with measuring():
        check()
        if 'E4' in sys.argv:ordered()
        if 'E5' in sys.argv:e5()
