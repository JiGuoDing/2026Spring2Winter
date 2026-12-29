"""Verify and distribute the entire crossing cohort, preserving exact prior lines."""
from base import D,R,P,js,sha,now
from jan_ranges import save,read,encoded
from archive_frame29 import pack,HOSTS
from history_ship29 import guard
from pathlib import Path
from grow29.audit import audit
import sys,time
ROOT=R/'grow29'
VERIFY=P/'grow29/verified.json'
OUT=R/'grow29_storage.json'
TAG='unified_grow29'
def verify(write):
    assert __debug__
    if write:
        t=time.monotonic()
        while not VERIFY.exists():
            if time.monotonic()-t>21600:raise TimeoutError('check grow29 publication')
            time.sleep(10)
    v=read(VERIFY);s=read(ROOT/'summary.json')
    assert v['summary_sha256']==sha(ROOT/'summary.json') and v['parent_sha256']==s['previous_sha256']==sha(R/'track29_w12/summary.json')
    assert v['original']==58630 and v['added_regular']==42390 and v['ordered_prior_bytes'] and v['full_trigger_replay']
    assert s['version']=='grow29' and not any(s[k] for k in ('cache_measured','model_execution','sampled'))
    assert len(s['files'])==10 and all(sha(ROOT/k)==h for k,h in s['files'].items())
    assert all(sha(D/k)==h for k,h in s['code'].items())
    levels=read(ROOT/'levels.json')
    assert [x['wave'] for x in levels]==list(range(12,v['through']+1))
    assert levels[-2]['requests']<100000<=levels[-1]['requests']==v['requests']
    assert levels[-1]['users']==v['users']==1560
    print(now(),'independent audit',v['requests'],flush=True)
    assert audit(ROOT)==v
    print(now(),'publication',v['summary_sha256'],flush=True)
    owners={k:('gpu05' if k in ('trace.jsonl.gz','cases.jsonl.gz','waves.json','environment.json') else 'gpu04') for k in s['files']}
    common={p.name:p for p in [VERIFY,ROOT/'summary.json',D/'grow_store29.py',P/'grow29/execution.json',P/'grow29/review_inputs.json']}
    for f in ['README.md','execute.py','audit.py','cohorts.py','reviews.py','publish.py','test_cohorts.py','test_audit.py']:
        common['grow29/'+f]=D/'grow29'/f
    for n in range(13,v['through']+1):
        name='batch/%02d_summary.json'%n
        common[name]=P/'grow29'/str(n)/'summary.json'
    hosts={}
    for host in HOSTS:
        files={**common,**{k:ROOT/k for k,h in owners.items() if h==host}}
        hosts[host]=pack(host,TAG,files,write and not OUT.exists())
    doc=dict(hosts=hosts,files=owners,verification=v,summary_sha256=sha(ROOT/'summary.json'),
             cumulative=True,original_lines_reused=True,model_execution=False,cache_measured=False,draw_allowed=False)
    if write:save(OUT,encoded(doc))
    assert read(OUT)==doc
    print(now(),sha(OUT))
if __name__=='__main__':
    with guard('grow_store'):verify(sys.argv[1:]==['--follow'])
