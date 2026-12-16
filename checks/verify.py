"""Read-only audit of the R0/R1/R2 evidence, independent of the running services."""
from hashlib import sha256
import json
from pathlib import Path
from datetime import datetime

root=Path(__file__).resolve().parents[1]
ev=root/'docs'/'chapter-4-evidence'
step=root/'checks'/'step'
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(p):
    return sha256(p.read_bytes()).hexdigest()
def verify_r0():
    runs=list((ev/'R0').glob('r0-*.json'))
    assert len(runs)>=4
    for f in runs:
        v=read(f)
        assert len(v['checks'])==9 and v['finished']>v['started']
        assert v['url'].startswith('http://r0-') and '.localhost:3001/' in v['url']
        assert v['checks'][-1]['detail'] is True
    assert all(x['status']==200 and x['revision2'] for x in read(ev/'R0'/'restart.json'))
    print('R0:',len(runs),'completed UI runs and restart check')
def verify_r1():
    d=ev/'R1'
    hooks=[json.loads(s) for s in (d/'hooks.ndjson').read_text().splitlines() if s]
    raw=(d/'notify.txt').read_text()
    for run in ['native','with-extension']:
        test=read(d/(run+'.json'))
        assert test['readerReadOnly'] and not test['readerAdmin'] and test['oldRereadEqual']
        assert test['anonymousStep']==400
        signals=[x for x in hooks if x['workspace']==test['workspace']]
        releases=[x for x in test['operations'] if x.get('path','').endswith('/release')]
        assert len(signals)==len(releases)==2
        for i,version in enumerate(['A','B']):
            assert signals[i]['event']=='tag' and signals[i]['mentionsPart']
            assert datetime.fromisoformat(signals[i]['utc'])<datetime.fromisoformat(releases[i]['utc'])
            rev=test['revisions'][i]
            assert rev['version']==version and rev['status']=='RELEASED'
            assert rev['attrs']['flow_m3_h']==100+5*i
            assert rev['passport']=='NA-100-'+version+'.pdf'
            assert len(rev['files'])==3
            for name,details in rev['files'].items():
                p=(step if name.endswith('.step') else root/'checks'/'pdm')/'fixtures'/name
                assert digest(p)==details['sha256'] and p.stat().st_size==details['bytes']
            if run=='with-extension':
                assert any(test['workspace'] in s and '"revision" : "'+version+'"' in s for s in raw.splitlines())
        assert test['revisions'][1]['excluded']==['NA-100-A.pdf']
    assert 'EXTENSION_REMOVED' in raw and 'Triggers remaining: 0' in raw
    print('R1: two workspaces, read-only checks, 4 tag events and 2 release events')
def verify_r2():
    g=step/'generated'
    metrics=read(g/'metrics.json')
    assert metrics['negative']['previousGlbUnchanged']
    assert metrics['config']==read(step/'config.json')
    views=read(g/'viewers.json')['results']
    assert len(views)==6 and len(metrics['models'])==3
    for m in metrics['models']:
        code=Path(m['file']).stem
        assert digest(step/'fixtures'/m['source'])==m['sha256']
        assert digest(g/m['file'])==m['glbSha256']
        assert digest(step/'config.json')==m['configSha256']
        assert m['validation']['numErrors']==m['validation']['numWarnings']==0
        for engine in ('Three','Babylon'):
            v,=[v for v in views if v['engine']==engine and v['code']==code]
            assert v['triangles']==m['triangles']
            assert max(abs(a-b) for a,b in zip(v['mm'],m['expectedMm']))<=metrics['config']['toleranceMm']
    direct=read(ev/'R1'/'derived.json')
    assert direct['sha256']==read(ev/'R1'/'download.json')['sha256']==digest(step/'fixtures'/'NA-100.step')
    assert direct['glbSha256']==digest(g/'NA-100.glb')
    print('R2: 3 pairs of STEP and GLB, 6 renders, hash match for STEP downloaded from B')
if not __debug__: raise RuntimeError('Enable Python assertions')
verify_r0()
verify_r1()
verify_r2()
