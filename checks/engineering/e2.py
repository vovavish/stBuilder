"""Generate a paired E2 schedule or analyse a complete observation ledger (Python 3.10+)."""
from argparse import ArgumentParser
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import random
from statistics import median

MODES = ('A1', 'A2', 'A3')
WINDOWS = {'plan': 180, 'thesis': 300}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def make_plan(seed, protocol):
    rng = random.Random(seed)
    duration = WINDOWS[protocol] * 1000
    sessions = []
    for n in range(1, 11):
        # Numbers refer to the lines of the immutable 100-item fixture manifest.
        products = rng.sample(range(1, 101), 20)
        offsets = sorted(rng.sample(range(1000, duration - 1000), 20))
        shift = (n - 1) % 3
        order = list(MODES[shift:] + MODES[:shift])
        if (n - 1) // 3 % 2:
            order[1], order[2] = order[2], order[1]
        sessions.append(dict(session=n, order=order, changes=[
            dict(item=i, offsetMs=t) for i,t in zip(products,offsets,strict=True)
        ]))
    plan = dict(seed=seed, protocol=protocol, items=100, issueMs=duration, endMs=duration+120000,
                modes=dict(A1='export-60', A2='poll-60', A3='event-reconcile-300'), sessions=sessions)
    plan['id'] = sha256(json.dumps(plan, sort_keys=True, separators=(',',':')).encode()).hexdigest()
    return plan


def quantile(data, p):
    return sorted(data)[math.ceil(p * len(data))-1] if data else None


def summary(data):
    times = [v for v in data if v is not None]
    return dict(total=len(data), completed=len(times), unfinished=len(data)-len(times),
                medianMs=median(times) if times else None, p95Ms=quantile(times,0.95))


def valid_time(v):
    return type(v) in (int,float) and math.isfinite(v) and v>=0


def analyse(plan, rows, draws=2000):
    require(plan == make_plan(plan['seed'],plan['protocol']), 'Schedule or protocol changed')
    schedule = {(s['session'], v['item']): v['offsetMs'] for s in plan['sessions'] for v in s['changes']}
    expected = {(m,n,k) for m in MODES for n,k in schedule}
    inputs = set()
    groups = defaultdict(list)
    for row in rows:
        m,n,i = row['mode'],row['session'],row['item']
        require(row['planId'] == plan['id'], 'Incompatible schedule')
        require((m,n,i) in expected, 'Duplicate or unplanned change')
        expected.remove((m,n,i))
        digest = row['fixtureSha256']
        require(len(digest)==64 and all(c in '0123456789abcdef' for c in digest), 'Missing input hash')
        inputs.add(digest)
        t0,t2 = row['sourceMs'],row['readyMs']
        require(valid_time(t0) and t0<=plan['issueMs'], 't0 outside issue window')
        require(valid_time(row['observedUntilMs']) and row['observedUntilMs']>=plan['endMs'],
                'Incomplete observation window')
        require(t2 is None or (valid_time(t2) and t0<=t2<=row['observedUntilMs']), 'Invalid ready time')
        require(type(row['correct']) is bool, 'Missing integrity check')
        done = row['correct'] and t2 is not None and t2<=plan['endMs']
        groups[m,n].append((schedule[n,i], t2-t0 if done else None))
    require(not expected, 'Missing observations. Record unfinished changes explicitly with null readyMs.')
    require(len(inputs)==1, 'Cannot compare different input manifests')
    result = dict(planId=plan['id'], fixtureSha256=inputs.pop(), resamples=draws, methods={})
    rng = random.Random(plan['seed'])
    # Sample whole sessions. Use the same index vectors for each mode.
    indices = [rng.choices(range(10),k=10) for _ in range(draws)]
    for m in MODES:
        blocks = [[delta for _,delta in sorted(groups[m,n])] for n in range(1,11)]
        total = summary([v for s in blocks for v in s])
        total['sessions'] = [dict(session=n,**summary(s)) for n,s in enumerate(blocks,1)]
        total['meetsP1'] = total['unfinished']==0 and total['p95Ms']<=120000
        estimates = [quantile([v for k in ids for v in blocks[k] if v is not None],.95) for ids in indices]
        good = [v for v in estimates if v is not None]
        total['p95CompletedIntervalMs'] = [quantile(good,.025),quantile(good,.975)]
        total['emptyResamples'] = len(estimates)-len(good)
        result['methods'][m] = total
    return result


def main():
    cli = ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='cmd',required=True)
    gen = sub.add_parser('plan')
    gen.add_argument('--seed', type=int, default=20261217)
    gen.add_argument('--protocol', choices=WINDOWS, default='plan')
    gen.add_argument('file',type=Path)
    report = sub.add_parser('report')
    report.add_argument('file',type=Path)
    report.add_argument('observations',type=Path)
    args = cli.parse_args()
    if args.cmd=='plan':
        plan = make_plan(args.seed,args.protocol)
        args.file.parent.mkdir(exist_ok=True,parents=True)
        with args.file.open('x',encoding='utf8') as target:
            json.dump(plan,target,indent=2)
        print('Plan only, no observations:',plan['id'],plan['endMs'],'ms per session')
    else:
        plan = json.loads(args.file.read_text(encoding='utf-8-sig'))
        lines = args.observations.read_text(encoding='utf-8-sig').splitlines()
        print(json.dumps(analyse(plan,[json.loads(x) for x in lines if x.strip()]),indent=2))


if __name__ == '__main__':
    main()
