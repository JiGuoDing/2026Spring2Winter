"""只读复核第一章既有收据、核验表与独立工具压测。使用 Python 3.10 或更高版本。"""
import csv
import json
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
OPS = ROOT / 'docs/operations'
FORMAL = OPS / 'exp3_formal_20261220_1553'


def read_event(archive, event, repeat):
    prefix = f'formal-autonomous-scale/{event}_r{repeat}/'
    accepted = json.loads(archive.read(prefix + 'accepted.json'))
    results = json.loads(archive.read(prefix + accepted['file']))
    target, = (r['target'] for r in results['rows'] if r['arm'] == 'DARP')
    return target


def turns_and_calls(target, row):
    per_turn = {k: len(t['choice']['message'].get('tool_calls') or [])
                for k, t in enumerate(target['timing']['inference'], 1)
                if t['choice']['message'].get('tool_calls')}
    order = target['log']['ordering']
    assert Counter(x['turn'] for x in order) == per_turn
    executed = {k: Counter() for k in per_turn}
    for item in target['trace']:
        if not item['calls']:
            continue
        # 暂缓后重提的逻辑步骤不能靠数组下标对齐。实际发往后端的步骤须可唯一定位。
        rec, = (x for x in order if x['step'] == item['step'])
        assert not rec['wait']
        executed[rec['turn']][item['kind']] += len(item['calls'])
    totals = sum(executed.values(), Counter())
    receipts = [v for v in target['timing']['gpu04'] if v['tool'] in ('sql', 'rag')]
    assert totals == Counter(x['tool'] for x in receipts)
    assert sum(totals.values()) == int(row['calls'])
    return [(n, executed[t]['sql'], executed[t]['rag']) for t, n in per_turn.items()]


def describe(items):
    turns = [x for seq in items for x in seq]
    pairs = [(a, b) for seq in items for a, b in zip(seq, seq[1:])]
    counts = Counter(q + r for _, q, r in turns)
    return dict(events=len(items), events_with_several_tool_turns=sum(len(seq)>1 for seq in items),
                events_with_mix_change=sum(len({x[1:] for x in seq})>1 for seq in items),
                tool_turns=len(turns), requested=sum(n for n, q, r in turns),
                requested_several=sum(n>1 for n, q, r in turns),
                actual=sum(q+r for n, q, r in turns), actual_distribution=dict(sorted(counts.items())),
                calls_in_multi_access_turns=sum(q+r for n, q, r in turns if q+r>1),
                adjacent_pairs=len(pairs), mix_changes=sum(a[1:]!=b[1:] for a,b in pairs),
                count_changes=sum(sum(a[1:])!=sum(b[1:]) for a,b in pairs))


def main():
    with (FORMAL/'tables/tasks.csv').open(encoding='utf-8-sig') as f:
        rows = [r for r in csv.DictReader(f) if r['phase']=='autonomous' and r['arm']=='DARP']
    events, rounds = {}, set()
    with ZipFile(FORMAL/'evidence/receipts.zip') as archive:
        for row in rows:
            event, repeat = row['event'], int(row['round'])
            assert (event,repeat) not in rounds
            rounds.add((event,repeat))
            target = read_event(archive,event,repeat)
            result = dict(dual=row['dual']=='True', turns=turns_and_calls(target,row))
            assert events.setdefault(event,result)==result
            if event=='E06' and repeat==1:
                times = {kind:round(sum(x['client_ms'] for x in target['timing']['gpu04']
                                        if x['tool']==kind),4) for kind in ('rag','sql')}
    assert len(events)==18 and rounds=={(e,r) for e in events for r in range(1,5)}
    data = {k:describe([v['turns'] for v in events.values() if keep is None or v['dual']==keep])
            for k,keep in [('all',None),('pass',True),('other',False)]}
    data['E06_first_client_ms']=times
    data['per_event_columns']=['requested','actual_sql','actual_rag']
    data['per_event']=events
    raw=json.loads((OPS/'gpu04_scale_20261216/load/summary.json').read_text(encoding='utf-8-sig'))
    data['separate_scale_load']=[{k:v[k] for k in ('tool','workers','n','rps','client_ms')}
                                 for v in raw['results'] if v['backend']=='scale' and v['n']==24]
    print(json.dumps(data,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
