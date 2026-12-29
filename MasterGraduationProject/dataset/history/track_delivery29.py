"""Separate immutable cumulative releases. Recheck causal joins and distribute between hosts."""
from base import D,P,R,sha,js,now
from history_ship29 import read,guard
from archive_frame29 import pack
from jan_ranges import encoded,save
from collections import Counter
from datetime import date,timedelta
import gzip,json,sys,time
SOURCES=['track29','track29_w11','track29_w12']
FILES={'requests.jsonl.gz','bindings.jsonl.gz','trace.jsonl.gz','cases.jsonl.gz','users.json','waves.json','policy.json'}
SRC=['policy.py','reference.py','waves.py','build.py','release.py','queue.py','test_policy.py','test_reference.py','test_waves.py','README.md']
STAGE=P/'track29'
STATE=R/'track_delivery29_progress.json'

def audit(target,doc):
    due={};cases=Counter();tasks={};unique=set()
    with gzip.open(target/'cases.jsonl.gz','rb') as f:
        for r in map(json.loads,f):
            cases[r['state']]+=1
            if r['state']!='requested':continue
            k=r['request_id'];when=r['at'];day=date.fromisoformat(when[:10])
            assert k not in due and r['source'] not in tasks and r['source_at']<r['trigger']['ready']<=when
            assert when.startswith(str(day)+'T08:') and r['trigger']['ready']==str(day)+'T00:00:00Z'
            if r['scope']=='wiki':
                assert day==date.fromisoformat(r['source_at'][:10])+timedelta(days=1)
                assert r['trigger']['stat_day']==str(day-timedelta(days=2))
            else:assert r['scope']=='filings' and r['trigger']['new_filings']
            due[k]=r;tasks[r['source']]=r
    source={};last=None;total=0;reviews=Counter()
    with gzip.open(target/'requests.jsonl.gz','rb') as a,gzip.open(target/'bindings.jsonl.gz','rb') as b:
        for request,binding in zip(a,b,strict=True):
            r=json.loads(request);u=json.loads(binding);total+=1;k=r['id'];pos=(r['at'],k)
            assert k==u['id'] and k not in unique and (last is None or pos>last)
            unique.add(k);last=pos
            actor=(r['tenant'],r['user'],u['scope'],u['object'],u['params'])
            if k in tasks:
                assert tasks[k]['source_at']==r['at'] and tasks[k]['scope']==u['scope'] and tasks[k]['intent']==u['intent']
                source[k]=actor
            if k in due:
                t=due[k];assert r['at']==t['at'] and u['case_source']==t['source'] and source[t['source']]==actor
                assert u['action']=='scheduled_review' and r['parent'] is None
                reviews[t['scope']]+=1
            else:assert 'case_source' not in u and u['action']!='scheduled_review'
    assert total==doc['counts']['combined']['requests'] and len(source)==len(due)==sum(reviews.values())
    assert dict(reviews)==doc['counts']['tracking']['by_domain']
    assert doc['counts']['tracking']['sql_calls']==2*len(due)
    return dict(total=total,reviews=reviews,case_states=cases,first_step_and_followup=2*len(due))

def publish(tag,write):
    d=R/tag;marker=STAGE/(tag+'_verified.json');ack=read(marker);doc=read(d/'summary.json')
    assert __debug__ and tag in SOURCES and ack['summary_sha256']==sha(d/'summary.json')
    assert ack['checked'] and ack['original_lines'] and doc['verified_original_lines'] and not doc['sampled']
    assert doc['files']==ack['files'] and set(doc['files'])==FILES
    assert all(sha(d/f)==h for f,h in doc['files'].items())
    assert all(sha(D/k)==h for k,h in doc['code'].items())
    assert doc['counts']['inherited']['requests']==50101 and not doc['cache_measured']
    validated=audit(d,doc)
    assert validated['total']==ack['combined']
    dest=R/(tag+'_storage.json')
    common={k.name:k for k in (d/'summary.json',marker,D/'track_delivery29.py')}
    common.update({'track/'+name:D/'track'/name for name in SRC})
    owners={name:('gpu05' if name in {'trace.jsonl.gz','cases.jsonl.gz','waves.json'} else 'gpu04') for name in FILES}
    if tag=='track29_w11':owners={n:('gpu04' if h=='gpu05' else 'gpu05') for n,h in owners.items()}
    hosts={}
    for h in ['gpu04','gpu05']:
        files=dict(common)
        files.update({name:d/name for name,host in owners.items() if host==h})
        hosts[h]=pack(h,'workload_'+tag,files,write and not dest.exists())
    item=dict(hosts=hosts,files=owners,summary_sha256=sha(d/'summary.json'),checks=validated,
        cumulative=True,original_lines_reused=True,model_execution=False,cache_measured=False,draw_allowed=False)
    if write:save(dest,encoded(item))
    assert read(dest)==item
    print(now(),tag,sha(dest),validated,flush=True)
    return sha(dest)
def follow():
    done={}
    for tag in SOURCES:
        t=time.monotonic()
        while not (STAGE/(tag+'_verified.json')).exists():
            if time.monotonic()-t>8*3600:raise TimeoutError(tag)
            time.sleep(10)
        done[tag]=publish(tag,True)
        js(STATE,dict(utc=now(),receipts=done,latest=tag,closed=len(done)==3,cumulative=True))
if __name__=='__main__':
    with guard('track_delivery'):
        if sys.argv[1:]==['--follow']:follow()
        elif len(sys.argv)==2 and sys.argv[1] in SOURCES:publish(sys.argv[1],False)
        else:raise ValueError('specify a version to check, or --follow to ship')
