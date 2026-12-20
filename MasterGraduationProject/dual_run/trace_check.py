"""Replay recorded model actions against scheduling only. Never calls model or tools."""
from collections import Counter
import json
from pathlib import Path
import sys
from . import candidate
from .dependencies import Gate
from .overview_gate import FixedOverviewGate
from .runtime import read, save


def trace(root):
    events=candidate.load(root/'candidate')[-1]
    result=[]
    for receipt in sorted((root/'paired').glob('*/accepted.json')):
        data=read(receipt.parent/read(receipt)['file'])
        for r in data['rows']:
            v=events[r['event']]['online_visible']
            t=r['target']
            gate=Gate(v,{})
            alt=FixedOverviewGate(v,{})
            observed=iter(t['log'].get('ordering',[]))
            deferred=Counter()
            released=Counter()
            executed=set()
            for i,turn in enumerate(t['timing']['inference'],1):
                tools=turn.get('choice',{}).get('message',{}).get('tool_calls') or []
                for call in tools:
                    fn=call['function']
                    try:
                        args=json.loads(fn['arguments'])
                    except (ValueError,TypeError):
                        continue
                    log=next(observed)
                    assert log['turn']==i and log['step']==args.get('step_id','')
                    for policy in (gate,alt):
                        policy.done=set(log['ready'])
                        policy.turn=i
                    wait=gate.defer(fn['name'],args)
                    new_wait=alt.defer(fn['name'],args)
                    assert gate.log['ordering'][-1]==log
                    assert alt.log['ordering'][-1]['wait'] in (log['wait'],[])
                    if wait:
                        deferred[log['step']]+=1
                        if not new_wait:
                            released[log['step']]+=1
                    else:
                        assert not new_wait
                        executed.add(log['step'])
            assert next(observed,None) is None
            assert sum(deferred.values())==t['log'].get('deferred',0)
            result.append(dict(event=r['event'],arm=r['arm'],thinking=r['thinking'],steps=r['steps'],
                               deferred=dict(deferred),not_resubmitted=sorted(deferred.keys()-executed),
                               hypothetical_fixed=dict(released)))
    return result


if __name__=='__main__':
    root=Path(sys.argv[1])
    rows=trace(root)
    assert len(rows)==66
    save(root/'ordering_check.json',rows)
    print('Recorded tasks:',len(rows),'with deferrals:',sum(bool(r['deferred']) for r in rows))
