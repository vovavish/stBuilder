"""Measurement-side listener for the same DocDoku release trigger as checks/engineering/relay.cjs."""
from trial import *
import re,queue
from seed import call,session,base

class Bridge:
    def __init__(self,trial,seconds):
        self.t=trial
        self.messages=queue.Queue()
        self.ready=threading.Event();self.removed=threading.Event()
        self.key='r11_'+secrets.token_hex(6)
        space=trial.space
        require(re.fullmatch(r'CAT[A-F0-9]{8}',space),'R11 workspace only')
        k=self.key
        sql=f"""BEGIN;
DO $$ BEGIN IF current_database() <> 'docdokuplm' OR current_user <> 'plm_r1' THEN RAISE EXCEPTION 'Wrong stand'; END IF; END $$;
CREATE FUNCTION public.{k}() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN PERFORM pg_notify('{k}',json_build_object('kind','part.released','workspace',NEW.workspace_id,'part',NEW.partmaster_partnumber,'revision',NEW.version,'releaseDate',NEW.release_date)::text); RETURN NEW; END $$;
CREATE TRIGGER {k} AFTER UPDATE OF release_date ON public.partrevision FOR EACH ROW
WHEN (OLD.release_date IS NULL AND NEW.release_date IS NOT NULL AND NEW.workspace_id = '{space}') EXECUTE FUNCTION public.{k}();
COMMIT;
LISTEN {k};
\\echo BRIDGE_READY
"""
        sql+='SELECT pg_sleep(1);\n'*seconds
        sql+=f"""UNLISTEN {k}; BEGIN; DROP TRIGGER {k} ON public.partrevision; DROP FUNCTION public.{k}(); COMMIT;
\\echo EXTENSION_REMOVED
"""
        self.process=subprocess.Popen(['wsl.exe','-d','stBuilder-DocDoku-R1','--exec','sh','-c',
            'cd /opt/plm-r1 && docker compose exec -T db psql -X -qAt -v ON_ERROR_STOP=1 -U plm_r1 -d docdokuplm'],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW)
        def reader():
            for raw in self.process.stdout:
                s=raw.decode('utf8',errors='ignore').strip()
                if 'BRIDGE_READY' in s:self.ready.set()
                if 'EXTENSION_REMOVED' in s:self.removed.set()
                if 'part.released' in s and k in s:
                    event=json.loads(s[s.index('{'):s.rindex('}')+1])
                    if event['workspace']==space:
                        stamp=trial.stamp()
                        self.messages.put((stamp,event))
                if 'ERROR:' in s:print('Listener error',k,s[:140],flush=True)
        threading.Thread(target=reader,daemon=True).start()
        self.process.stdin.write(sql.encode());self.process.stdin.close()
        trial.info['extension']=k
        require(self.ready.wait(22),('bridge readiness',k))
    def next(self,timeout=10):
        return self.messages.get(timeout=timeout)
    def finish(self,limit=18):
        require(self.process.wait(timeout=limit)==0 and self.removed.wait(2),'extension not removed')
        self.t.info['removed']=True

def issue(t,writer,i,rev='B',offset=None):
    k=code(i)
    url=f'/workspaces/{t.space}/parts/{k}-{rev}/release'
    ts=t.stamp()
    resp=call(writer,'PUT',url)
    end=t.stamp()
    require(resp.json()['status']=='RELEASED',('release',k))
    obs=dict(item=i,code=k,revision=rev,plannedMs=offset,sourceMs=ts,ackMs=end)
    t.changes.append(obs)
    t.record('release',code=k,revision=rev,startMs=ts,ackMs=end)
    return obs

def signal(t,event,received):
    [cred]=list((t.area/'credentials').iterdir())
    token=read(cred)['eventToken']
    record=dict(mode='A3',trigger='event',code=event['part'],revision=event['revision'],
                arrivalMs=received,startMs=t.stamp(),signalBytes=len(json.dumps(event).encode()))
    t.calls.append(record)
    r=requests.post(t.url+'/engineering/events/'+str(t.source),json=event,
                    headers={'Authorization':'Bearer '+token},timeout=12)
    require(r.status_code==202,('webhook',r.status_code))
    job=r.json()
    record.update(acceptedMs=t.stamp(),job=job['id'],duplicate=job['duplicate'])
    if job['duplicate']:record.update(state='DUPLICATE',requests=0,sourceBytes=0)
    return record

def finish_signals(t):
    for c in t.calls:
        if c['trigger']=='event' and 'state' not in c:
            t.collect(c,dict(id=c['job']))

def change_session(key,name,mode,n,changes,window,period,series='E2',plan_id=None):
    t=Trial(key,name,mode,series,n)
    bridge=None
    try:
        t.start()
        # The three variants start from the same state, outside the measurement window.
        t.begin();t.request('A2' if mode!='A3' else 'A3');t.end()
        baseline=t.verify()
        t.info['baseline']=dict(readMs=t.info['measuredMs'],jobs=list(t.calls))
        writer=session()
        t.info.update(planId=plan_id,window=window,interval=period)
        if mode=='A3':bridge=Bridge(t,int(max(v['offsetMs'] for v in changes)/1000)+10)
        t.begin()
        errors=[]
        def capture(fn):
            def task():
                try:fn()
                except Exception as e:errors.append([type(e).__name__,str(e)[:125]])
            th=threading.Thread(target=task,daemon=True);th.start();return th
        def release():
            for v in changes:
                wait_until(t.zero+v['offsetMs']/1000)
                issue(t,writer,v['item'],offset=v['offsetMs'])
        def notify():
            for v in changes:
                received,event=bridge.next(timeout=window+10)
                signal(t,event,received)
        releasing=capture(release)
        listener=capture(notify) if bridge else None
        # At t=0 the common baseline has just been verified. The end boundary is exclusive for starts.
        for tick in range(period,window,period):
            wait_until(t.zero+tick)
            if t.stamp()>=window*1000:break
            t.request(expect=False)
            t.calls[-1]['scheduledMs']=tick*1000
        wait_until(t.zero+window)
        t.info['observedUntilMs']=t.stamp()
        t.end()
        releasing.join(5)
        if bridge:
            listener.join(5)
            require(not listener.is_alive(),'incomplete signal log')
            finish_signals(t);bridge.finish()
        require(not errors and not releasing.is_alive(),('release errors',errors))
        require(len(t.changes)==len(changes),'incomplete source ledger')
        ready_codes={e['code'] for e in t.log if e['type']=='ready' and e['revision']=='B' and not e['duplicate']}
        state=t.verify(ready_codes)
        require(len(state)==t.size+len(ready_codes),'final version set')
        require(not t.guest(),'automatic publication')
        for c in t.changes:
            match=[e for e in t.log if e['type']=='ready' and e['code']==c['code'] and e['revision']=='B' and not e['duplicate']]
            if not match:
                c.update(detectedMs=None,filesMs=None,readyMs=None,job=None,correct=False)
                continue
            require(len(match)==1 and match[0]['reused'],('candidate',c['code'],len(match)))
            ready=match[0];k=c['code']
            detected=[e['t'] for e in t.log if e['type']=='index' and [k,'B'] in e['changed']]
            detected.extend(e['startMs'] for e in t.calls if e.get('code')==k and e['trigger']=='event')
            fetched=[e['t'] for e in t.log if e['type']=='fetched' and e['code']==k and e['revision']=='B']
            c.update(detectedMs=min(detected),filesMs=min(fetched),readyMs=ready['t'],job=ready['job'],
                     correct=state[k,'B']['revisionId']==ready['id'] and state[k,'B']['state']=='READY')
        successful=[c['readyMs']-c['sourceMs'] for c in t.changes
                    if c['correct'] and c['readyMs'] is not None and c['readyMs']<=window*1000]
        t.info['withinWindow']=len(successful)
        if series=='E2':
            # Boundary reconciliation is reported separately, never credited as on-time.
            previous=len(t.calls)
            final=t.request(expect=False)
            t.info['boundary']=t.calls.pop()
            t.info['boundary']['scheduledMs']=window*1000
            if final['state']=='DONE':
                t.verify({v['code'] for v in t.changes})
        t.save()
        print(utc(),name,'completed',len(successful),'of',len(t.changes),'latency ms',
              round(statistics.median(successful)) if successful else None,flush=True)
    except Exception as e:
        t.info['error']=str(e)[:240];t.save('failed');raise
    finally:t.close()

if __name__=='__main__':
    for i,m in enumerate(sys.argv[1:]):
        key={'A3':'pilot-b','A2':'pilot-c','A1':'pilot'}[m]
        changes=[dict(item=j,offsetMs=t) for j,t in enumerate([1200,2900,4200,7100],1)]
        change_session(key,key+'-'+m+'-update',m,1,changes,24,30 if m=='A3' else 10,'pilot')
