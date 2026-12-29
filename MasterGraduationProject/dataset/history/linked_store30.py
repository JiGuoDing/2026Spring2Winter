"""Validate one complete chronological release and split its files between the assigned hosts."""
from base import D,R,P,sha
from jan_ranges import read,save,encoded
from archive_frame29 import pack,HOSTS
from linked30.audit import audit
import sys
PIN='e1647da0cfcc20e209cfe245e9a1966aa197ef361803f7c540b14b4baf15f7f0'
def run(write):
    root=R/'linked30';f=root/'summary.json';v=P/'linked30/verified.json'
    out=R/'linked30_storage.json'
    assert __debug__ and sha(f)==PIN
    proof=read(v);doc=read(f)
    assert proof['summary_sha256']==PIN and proof['requests']==109369 and proof['added_linked']==7653
    assert proof['parent_sha256']==doc['previous_sha256']==sha(R/'grow29/summary.json')
    assert proof['full_trigger_replay'] and proof['independent_results'] and proof['ordered_prior_bytes']
    assert all(sha(D/k)==h for k,h in {**doc['code'],**doc['inputs']}.items())
    assert len(doc['files'])==13 and all(sha(root/k)==h for k,h in doc['files'].items())
    assert not any(doc[k] for k in ['cache_measured','model_execution','sampled'])
    print('checking release')
    assert proof==audit(root)
    print('verified',proof['requests'],proof['sql_calls'])
    owners={k:('gpu05' if k in {'trace.jsonl.gz','cases.jsonl.gz','waves.json','environment.json','linked_execution.json'} else 'gpu04')
            for k in doc['files']}
    common={p.name:p for p in [f,v,D/'linked_store30.py',P/'linked30/plan.json']}
    for name in ('audit.py','execute.py','finance.py','plan.py','publish.py','README.md','test_finance.py','test_plan.py','test_wiki.py','wiki.py'):
        common['linked30/'+name]=D/'linked30'/name
    receipts={}
    for host in HOSTS:
        paths={**common,**{k:root/k for k,h in owners.items() if h==host}}
        receipts[host]=pack(host,'unified_linked30',paths,write and not out.exists())
    result=dict(summary_sha256=PIN,files=owners,hosts=receipts,verification=proof,cumulative=True,draw_allowed=False,
             model_execution=False,cache_measured=False)
    if write:save(out,encoded(result))
    assert read(out)==result
    print(sha(out))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
