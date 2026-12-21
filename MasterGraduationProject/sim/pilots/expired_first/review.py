"""Validate trace pairs and evicted answers, then export descriptive comparisons."""
from collections import Counter, defaultdict
from bisect import bisect_right
import csv
import gzip
import sys
from pathlib import Path

import numpy as np
from sim.audit_adaptive_gdsf import collect_one, inputs, summarize
from sim.audit_safe_reuse import timestamp
from sim.run_safe_reuse import write_rows
from .trial import HERE, DEFAULT, CASES, TEST_STREAMS, V12_DIR, FULL, check, digest, read, write_json

def getrows(p):
    with gzip.open(p, 'rt', encoding='utf8') as f:
        return list(csv.DictReader(f))

def classify(t):
    return "miss" if t["kind"] == "miss" else ("unsafe" if int(t["unsafe"]) else "safe")

def analyze(dest):
    lock = check()
    info = read(dest / 'pilot.json')
    assert info['runner'] == digest(HERE/'trial.py') and info['lock'] == digest(DEFAULT/'lock.json')
    assert info['baseline_manifest'] == digest(DEFAULT/'SHA256SUMS')
    daily = dict(lock['reuse']['daily_counts'])
    with np.load(V12_DIR/'query_embeddings_v1.npz', allow_pickle=False) as z:
        vec = dict(zip(z['query_texts'].tolist(), z['embeddings'].astype(np.float32)))
    results, intervals, changes, groups = [], [], [], []
    run_map = defaultdict(list)
    group = defaultdict(Counter)
    totals = Counter()
    for s in TEST_STREAMS:
        data, version = inputs(s, 0)
        for ix, req in enumerate(data.values()):
            req['order'] = ix
        origin = timestamp('2024-05-15T00:00:00Z')
        notices = defaultdict(list)
        for line in (V12_DIR / f'updates/{s}_updates.jsonl').read_bytes().splitlines():
            ev = __import__('json').loads(line)
            notices[ev['domain']].append(timestamp(ev['timestamp'])-origin)
        for v in notices.values():
            v.sort()
        for case in CASES:
            stem = f"{s}_{FULL}"
            copy = dest / case / (stem+'.baseline.csv.gz')
            ref = DEFAULT / case / (stem+'.csv.gz')
            assert gzip.decompress(copy.read_bytes()) == gzip.decompress(ref.read_bytes())
            traces = []
            for label, root in [('current', DEFAULT), ('priority', dest)]:
                result, a, _ = collect_one(root, case, s, FULL, lock, data, version, vec)
                trace = getrows(root / case / (stem+'.csv.gz'))
                assert result['unsafe'] == result['stale'] and result['counts']['mismatch'] == 0
                assert [t['req_id'] for t in trace] == list(data)
                ok = np.array([int(t['accurate']) and int(t['unsafe']) == 0 and
                               float(t['fg_ms']) <= lock['slo'] for t in trace], dtype=float)
                a = np.column_stack([a,ok])
                traces.append(trace)
                evicted = 0
                if label == 'priority':
                    victims = read(root / case / (stem+'.victims.json'))
                    evicted = len(victims)
                    assert evicted == result["gdsf_checks"]["age_evicted"]
                    assert len({v[1] for v in victims}) == evicted
                    for tm, rid, d, count, size, incoming in victims:
                        q = data[rid]
                        src = trace[q['order']]
                        assert src['kind']=='miss' and q['domain']==d and size>0
                        elapsed = tm-(q['ts']-origin)
                        assert elapsed >= float(src['fg_ms'])/1000-1e-6
                        assert count == bisect_right(notices[d],tm)
                        assert (elapsed*daily[d]/86400 + count-q['notices'])/2 > lock['reuse']['budget']
                    totals['aged_victims'] += evicted
                totals['hits'] += result['counts']['exact']+result['counts']['semantic']
                totals['rows'] += len(trace)
                run_map[case,label].append((result,a,evicted))
            transitions = Counter()
            for x,y in zip(*traces, strict=True):
                req = data[x['req_id']]
                transitions[classify(x),classify(y)] += 1
                for key, value in [('domain',req['domain']),('regime',req['eval_only']['regime_tag'])]:
                    c = group[case,key,value]
                    c['requests'] += 1
                    c['safe_change'] += (classify(y)=='safe')-(classify(x)=='safe')
                    c['unsafe_change'] += int(y['unsafe'])-int(x['unsafe'])
                    c['total_ms_change'] += float(y['fg_ms'])-float(x['fg_ms'])
            for (b,t),n in transitions.items():
                changes.append(dict(case=case,stream=s,before=b,after=t,n=n))
    for (case,key,v),counts in group.items():
        groups.append(dict(case=case,dimension=key,group=v,**counts))
    for case in CASES:
        for label in ('current','priority'):
            runs=run_map[case,label]
            for name,batch in list(zip(TEST_STREAMS,[[u] for u in runs])) + [('all',runs)]:
                a=np.vstack([u[1] for u in batch])
                row=summarize(case,FULL,[u[0] for u in batch],a)
                assert row['stream']==name
                row.update(variant=label, sloadmit=int(a[:,-1].sum()),slo_pct=100*a[:,-1].mean(),
                           hits_unsafe_pct=100*row['unsafe']/(row['unsafe']+row['safe']),
                           age_victims=sum(u[2] for u in batch))
                results.append(row)
                print(case,label,name,*[round(row[k],4) for k in ('mean_ms','safe','unsafe','pooled_p95',
                   'accuracy_pct','slo_pct','hits_unsafe_pct','age_victims')])
        delta = np.stack([y[1][:,[0,1,2,-1]]-x[1][:,[0,1,2,-1]] for x,y in
                          zip(run_map[case,'current'],run_map[case,'priority'], strict=True)])
        delta[:,:,1:] *= 100
        for size in (50,500,1500):
            k=15000//size
            rng=np.random.default_rng(42)
            samples=sum(rng.multinomial(k,np.full(k,1/k),size=10000) @ m
                        for m in delta.reshape(3,k,size,4).mean(axis=2))/(3*k)
            low,high=np.quantile(samples,[.025,.975],axis=0)
            for j,metric in enumerate(('mean_ms','safe_per100','unsafe_per100','slo_pct')):
                intervals.append(dict(case=case,block=size,metric=metric,priority_minus_current=delta[:,:,j].mean(),
                                      low=low[j],high=high[j]))
    assert totals['rows']==180000
    for table,items in [('summary',results),('intervals',intervals),('transitions',changes),('groups',groups)]:
        write_rows(dest/(table+'.csv'),items)
    report=dict(status='PASS',baseline_replays=6,priority_replays=6,**totals,
                review=digest(Path(__file__)), known_stale=0, mismatch=0, seed=42, bootstrap_samples=10000)
    write_json(dest/'review.json',report)
    print(report)
    with (dest/'SHA256SUMS').open('x',encoding='utf8',newline='\n') as f:
        for p in sorted(dest.rglob('*')):
            if p.is_file() and p.name!='SHA256SUMS':
                f.write(f'{digest(p)}  {p.relative_to(dest).as_posix()}\n')

if __name__=='__main__':
    assert __debug__ and sys.argv[1].isalnum()
    analyze(HERE/'runs'/sys.argv[1])
