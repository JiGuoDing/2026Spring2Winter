"""Controlled business audit, separate from model runs."""
from pathlib import Path
import sys
from . import candidate, isolated, protocol
from .runtime import Engine, eng, old, save, append

def run(root,mode):
    dest=root/('checks-'+mode)
    dest.mkdir()
    contract,docs,changes,events=candidate.load(root/'candidate')
    api=isolated.connect(root,dest,mode)
    ex=Engine(contract=contract,docs_v0=docs,docs_by_eid=changes,retriever=api)
    try:
        errors=[]
        rows=[]
        for key,ev in events.items():
            counts=[]
            for arm in eng.ARMS_ALL:
                record=ex.run_event(online_visible=ev['online_visible'],arm=arm,mode='controlled')
                ok=protocol.grade(ex,ev,record)
                branches=record['active_branches']
                expected=ev['eval_only']['expected_branches_target']
                if not ok or set(branches)!=set(expected):
                    errors.append([key,arm,record['score']['sql_missing'],record['score']['sql_mismatched'],branches,expected])
                counts.append(record['score']['total_calls'])
                append(dest/'runs.jsonl',record)
            full,base,strong,darp=counts
            if not (darp<=strong<=base and darp<=full):
                errors.append([key,'call order',counts])
            rows.append(dict(event=key,counts=counts))
            print(mode,key,counts,'issues',len(errors),flush=True)
        checks=old._check_boundary_suite(ex,contract,events)
        matched=isolated.verify(root,mode,api.calls)
        save(dest/'server.json',matched)
        save(dest/'summary.json',dict(rows=rows,errors=errors,checks=checks,matched=len(matched),status=api.status))
        print(mode,len(matched),errors,flush=True)
        assert not errors and len(rows)==18 and len(checks)==6 and all(c['passed'] for c in checks)
    finally:
        api.close()

if __name__=='__main__':
    for mode in sys.argv[2:] or ['light','scale']:
        run(Path(sys.argv[1]),mode)
