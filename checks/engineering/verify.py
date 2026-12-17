"""Offline audit of the recorded engineering runs. Requires no credentials or services."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

if not __debug__:
    raise SystemExit('Run with assertions enabled.')
repo = Path(__file__).resolve().parents[2]
evidence = repo / 'docs/chapter-4-evidence/implementation'
step = repo / 'checks/step'


def read(name):
    return json.loads((evidence / name).read_text(encoding='utf8'))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def when(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def audit():
    records = {}
    for row in (evidence / 'SHA256SUMS').read_text().splitlines():
        checksum, name = row.split('  ', 1)
        assert name not in records and digest(evidence / name) == checksum, name
        records[name] = checksum
    assert set(records) == {
        p.relative_to(evidence).as_posix() for p in evidence.rglob('*')
        if p.is_file() and p.name != 'SHA256SUMS'
    }
    jobs, checks = {}, {}
    for name in records:
        if '/run-' in name:
            r = read(name)
            assert r['id'] not in jobs and r['trace'] and r['bytes'] >= 0 and r['requests'] >= 0
            assert when(r['createdAt']) <= when(r['startedAt']) <= when(r['finishedAt'])
            assert all(t['stage'] and t['at'] for t in r['trace'])
            assert r['state'] in ('DONE', 'FAILED')
            if r['state'] == 'FAILED':
                assert all(r['problem'][k] for k in ('code', 'stage', 'reason', 'fix'))
            assert not any(s in json.dumps(r).lower() for s in [
                'bearer ', 'client_secret', 'eventtoken', 'password', 'contact', '@example.', 'authorization'
            ])
            jobs[r['id']] = r
        if name.endswith('ndjson'):
            for line in (evidence / name).read_text(encoding='utf8').splitlines():
                item = json.loads(line)
                checks.setdefault(item['check'], []).append(item)
    for item in checks['job']:
        job = jobs[item['id']]
        assert all(job[k] == item[k] for k in ['mode', 'bytes', 'requests', 'state'])
        assert (job['problem'] or {}).get('code') == item['error']
    assert set(jobs) == {i['id'] for i in checks['job']}
    print('K14:', len(jobs), 'recorded jobs with traces and matching logs')
    return jobs, checks


def reference():
    dims = json.loads((step / 'fixtures/dimensions.json').read_text())
    assert len(dims) == 3
    expected = {}
    for i, row in enumerate(dims):
        code = row['code']
        folder = repo / ('checks/engineering/fixtures' if i else 'checks/pdm/fixtures')
        paths = {
            'step': step / 'fixtures' / (code + '.step'),
            'drawing': folder / (code + '.dxf'),
            'passport': folder / (code + '-B.pdf'),
            'model': step / 'generated' / (code + '.glb'),
            'image': evidence.parent / 'R2' / (code + '-Three.png')
        }
        a, b, c = row['xyz_mm']
        values = {'Длина': [a, 'мм'], 'Ширина': [b, 'мм'], 'Высота': [c, 'мм'],
                  'Подача': [[105, 165, 255][i], 'м³/ч'], 'Напор': [[32, 38, 45][i], 'м'],
                  'Масса': [[72, 114, 158][i], 'кг'], 'Мощность': [[7.5, 11, 18.5][i], 'кВт'],
                  'Материал корпуса': ['Чугун', '']}
        expected[code] = dict(values=values, version='B.1', sha256={k: digest(v) for k,v in paths.items()})
    return expected


def verify():
    jobs, checks = audit()
    one = lambda k: checks[k][-1]
    expected = reference()
    control = read('catalog/E0.json')
    assert set(control) == {'A1', 'A2', 'A3'}
    assert len({jobs[r['job']]['sourceId'] for r in control.values()}) == 3
    for mode, value in control.items():
        assert value['records'] == expected
        r = jobs[value['job']]
        assert r['mode'] == mode and r['state'] == 'DONE' and len(r['result']) == 3
        assert all(not q['duplicate'] and not q['reused'] for q in r['result'])
    invalid = [jobs[n] for n in (31, 32, 33)]
    assert {r['mode'] for r in invalid} == set(control)
    assert all(r['problem']['code'] == 'STEP' and not r['result'] for r in invalid)
    assert len({next(t['input'] for t in r['trace'] if t['stage'] == 'CONVERT') for r in invalid}) == 1
    assert one('K17-invalid')['published'] == 0
    print('E0, K17: 3 sources x 3 pumps x (8 properties + 5 SHA-256) match. Invalid STEP rejected.')
    assert one('K1')['objects'] >= 3 and len(set(one('K2-identity')['mapping'].values())) == 3
    assert one('K3')['profileVersions'] == [1,2,3] and jobs[29]['problem']['code'] == 'UNIT'
    assert one('K4/K9')['passport'] == 'NA-100-B.pdf'
    assert {'CHECKSUM','STEP','PACKAGE','STATUS'} <= {(r['problem'] or {}).get('code') for r in jobs.values()}
    assert one('K5/K11')['retained'] == one('K12')['available'] == 12
    for name in ('catalog', 'events'):
        tx = read(name+'/transaction.json')
        assert tx['K3']['rawValue'] == '25' and tx['K3']['value'] == '90'
        assert 'local pages' in tx['K6'] and 'P2003' in tx['K11'] and tx['unchanged'] == 12
    for test in checks['K6-schedule']:
        a,b = sorted((jobs[k] for k in test['jobs']),key=lambda r:r['id'])
        assert a['sourceId'] == b['sourceId'] and a['request']['trigger'] == b['request']['trigger'] == 'poll'
        assert 60 <= (when(b['createdAt'])-when(a['createdAt'])).total_seconds() < 70
    log = (evidence/'events/bridge.log').read_text().splitlines()
    first, repeat, second = [json.loads(s) for s in log if s.startswith('{')]
    assert first['id'] == repeat['id'] != second['id'] and repeat['duplicate']
    assert 'SIMULATED_LOSS NA-250' in log and log[-1].startswith('EXTENSION_REMOVED')
    before = one('Before scheduled check')['products']['NA-250']
    assert 'B.1' not in before and one('K7')['products']['NA-250']['B.1'] == 'READY'
    assert jobs[one('K7')['job']]['request']['trigger'] == 'reconcile'
    for sample in checks['K18']:
        assert when(sample['received']) < when(sample['convert']) and len(set(sample['pids'])) == 3
    print('K1-K7, K11-K12, K18: identity, rules, local index, scheduled poll, event recovery, files, processes')
    ui = read('ui/browser.json')
    assert len(ui['checks']) >= 7 and all(x['detail'] for x in ui['checks'])
    card = read('ui/card.json')
    assert card['sameCatalog'] and card['samePassport'] and card['version'] == 'B.1'
    review = read('ui/review.json')
    assert review['before'] == review['restored']
    assert (review['before']['flow'],review['after']['flow']) == ('100','105')
    assert [k for k,v in review['before']['files'].items() if review['after']['files'][k]!=v] == ['passport']
    assert all(v == expected['NA-100']['sha256'][k] for k,v in review['after']['files'].items())
    assert one('K9/K12-review')['verifiedFiles'] == 4
    r = jobs[one('K9/K12-review')['job']]
    assert r['result'][0]['reused'] and not any(e['stage']=='CONVERT' for e in r['trace'])
    print('K8-K10: Chrome',ui['chrome'],'Craft, GLB, DXF, PDF, mobile, publish and restore')
    start, end = (read('catalog/' + x + '.json') for x in ('before','after'))
    assert when(start['utc']) < when(end['utc'])
    assert start['pages'] == end['pages'] == [200,200]
    assert start['revisions'] == end['revisions'] and len(end['revisions']) == 3
    assert start['files'] == end['files'] and len(end['files']) == 12
    assert all(end['files'][code+'/'+k] == v for code,ref in expected.items()
               for k,v in ref['sha256'].items() if k!='step')
    print('Restart: 2 pages, 3 published revisions and all 12 file hashes preserved')
    draft = one('K13')
    assert draft['requests'] == 2 and draft['documents'] == 1 and draft['docstatus'] == 0
    lookup = read('catalog/erp-recovery.json')
    assert not lookup['posts'] and len(lookup['erpRows']) == 1
    assert lookup['erpRows'][0] == dict(name=draft['order'],docstatus=0,grand_total=170000,total_qty=2)
    assert one('K15-price')['updated'] == 86000 and one('K15-recovered')['price'] == 85000
    assert one('K15-service')['state'] == 'UNCONFIRMED' and one('K15-service')['available'] == 12
    print('K13, K15: ERP draft, retry, price change and recovery')
    samples = read('E6.json')
    assert len(samples)==15 and len({r['profile'] for r in samples})==1
    for code, ref in expected.items():
        group = [r for r in samples if r['code']==code]
        assert sorted(r['run'] for r in group)==list(range(1,6))
        for r in group:
            assert r['sha256']==ref['sha256']['step'] and r['glb']==ref['sha256']['model']
            assert r['errors']==r['warnings']==0 and r['totalMs']>=r['conversionMs']>0
            assert all(abs(d-ref['values'][k][0])<0.1 for k,d in zip(['Длина','Ширина','Высота'],r['dimensions'],strict=True))
        print('E6', code, 'median ms (process / conversion / stored read+SHA):',
              [median(r[k] for r in group) for k in ['totalMs','conversionMs','readAndHashMs']])
    from e2 import analyse
    recorded = repo / 'docs/chapter-4-evidence/R11'
    plan = json.loads((recorded / 'E2-plan.json').read_text(encoding='utf8'))
    log = [json.loads(s) for s in (recorded / 'E2-observations.ndjson').read_text(encoding='utf8').splitlines()]
    report = analyse(plan, log)
    assert len(log) == 600 and report == json.loads((recorded / 'K16.json').read_text(encoding='utf8'))
    for way, metric in report['methods'].items():
        print('K16 / E2', way, metric['completed'], '/ 200, p95 ms', round(metric['p95Ms'], 3), 'P1', metric['meetsP1'])


if __name__=='__main__':
    verify()
