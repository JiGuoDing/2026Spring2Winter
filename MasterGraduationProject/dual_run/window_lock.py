"""Pin workload from single-request probes only. No access to method traces."""
from pathlib import Path
import json
import sys
from .runtime import save,read,digest
from .candidate import sha
from .window_pilot import decide,summary


def lock(root):
    plans=read(root/'pilot_plans.json')
    checks={}
    for phase in ['measure','refined']:
        path=root/phase
        requests=[json.loads(s) for s in (path/'requests.jsonl').read_bytes().splitlines()]
        for r in requests:
            q=plans[r['n']]['queries'][r['query']]
            if not r['error']:
                assert q['rows']==r['result'] and digest([q['columns'],q['rows']])==r['digest']
        stats=summary(requests)
        assert stats==read(path/'summary.json')
        decision=decide(stats)
        assert decision==read(path/'decision.json')
        checks[phase]=dict(**decision,sha256=sha(path/'requests.jsonl'),server=sha(path/'server.json'))
    choice=checks['refined']['selected']
    assert not checks['measure']['selected'] and choice=='20'
    assert not any(r['error']for r in requests)
    assert all(not (root/k).exists()for k in ('workload_lock.json','candidate'))
    v=dict(selected=choice,orders=100000*int(choice),seed=20261220,phases=checks,
        query_sha=sha(root/'queries.json'),template_sha=sha(root/'templates.json'),
        plans_sha=sha(root/'pilot_plans.json'),pilot_sha=plans[choice]['sha256'],
        builder=plans[choice]['builder'],source=sha(Path(__file__)),unchanged_sql=True,
        rule='min feasible level, strictly increasing tier averages, ranked tier 1000..3000 ms')
    save(root/'workload_lock.json',v)
    print(choice,checks['refined']['levels'])


if __name__=='__main__':
    lock(Path(sys.argv[1]))
