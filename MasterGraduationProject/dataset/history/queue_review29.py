"""Keep all 3,869 original exclusions visible while comparing bodies and events by stable ID."""
from jan_ranges import D,R,P,read,save,sha,digest,encoded,now
from jan_download29 import lock
from archive_frame29 import bundle,HOSTS
from collections import Counter,defaultdict
import gzip,sys,time,json

DIR=P/'tail3108'
JAN=DIR/'queue_jan29'
REPORT=R/'queue_review29.json'
DETAIL=DIR/'queue_review29.jsonl.gz'
STORAGE=R/'queue_review29_storage.json'
DIAGNOSTICS=R/'opening_diagnostics29_storage.json'
WAIT=['queue_jan_read29_progress','bridge_read29_progress']

def stream(file,proof,n):
    assert sha(file)==proof
    with gzip.open(file,'rb') as f:rows=list(map(json.loads,f))
    mapping={r['page_id']:r for r in rows}
    assert len(mapping)==len(rows)==n
    return mapping

def signcheck(storage,label,paths):
    doc=read(storage)
    assert not doc['draw_allowed'] and not doc['integrated'] and set(doc['hosts'])==set(HOSTS)
    for host,ack in doc['hosts'].items():
        assert ack['receipt']['host']==host
        for name,path in paths.items():
            assert sha(path)==ack['receipt']['hashes']['phase2_20261225/'+label+'/'+name]

def compare(a,b):
    if (a['page_id'],a['rev'])!=(b['page_id'],b['rev']):raise ValueError('revision changed')
    if not a['verified']:return 'snapshot_review'
    if any(a[k]!=b['stub'][k] for k in ('rev','parent','ts','nbytes')):return 'stub_metadata_differs'
    if not b['stub_digest'] or not a['digest']:return 'digest_missing'
    if int(b['stub_digest'],36)!=int(a['digest'],36):return 'stub_digest_differs'
    return 'snapshot_consistent'

def run(publish):
    assert __debug__
    t0=time.monotonic()
    for n in WAIT:
        while True:
            path=R/(n+'.json')
            if path.is_file():
                state=read(path)
                if state['error']:raise RuntimeError(n+' '+state['error'])
                if state['closed']:break
            if not publish or time.monotonic()-t0>7200:raise TimeoutError(n)
            time.sleep(10)
    assert sha(DIAGNOSTICS)=='93225cb7e6e9e7cb9210b68a1e19b98d475b1512a436deeca5d063872914b9e5'
    names=['queue_jan_evidence29','queue_map29','queue_bridge29','bridge_index29']
    signcheck(DIAGNOSTICS,'opening_diagnostics29',{n+'.json':R/(n+'.json') for n in names})
    jan=R/'queue_jan_read29.json';bridge=R/'bridge_read29.json'
    js=R/'queue_jan_storage29.json';bs=R/'bridge_read29_storage.json'
    signcheck(js,'queue_jan_review29',{jan.name:jan,'checked.jsonl.gz':JAN/'checked.jsonl.gz'})
    signcheck(bs,'bridge_read29',{bridge.name:bridge,'checked.jsonl.gz':DIR/'bridge_read29/checked.jsonl.gz'})
    def info(n):return read(R/(n+'.json'))
    base=stream(DIR/'queue_map29.jsonl.gz',info('queue_map29')['data_sha256'],3869)
    events=stream(JAN/'evidence.jsonl.gz',info('queue_jan_evidence29')['details_sha256'],1329)
    bodies=stream(JAN/'checked.jsonl.gz',read(jan)['details_sha256'],1329)
    links=stream(DIR/'queue_bridge29.jsonl.gz',info('queue_bridge29')['details_sha256'],625)
    heads=stream(DIR/'bridge_read29/checked.jsonl.gz',read(bridge)['hashes']['checked.jsonl.gz'],154)
    assert events.keys()==bodies.keys() and not events.keys() & links.keys()
    assert heads.keys()=={k for k,v in links.items() if v['reason']=='unique_chain'}
    assert bodies.keys()|links.keys()<=base.keys()
    notes=[];joint=defaultdict(Counter)
    for pid,p in sorted(base.items()):
        row=dict(page_id=pid,in_fixed=p['in_fixed'],prior=p['next_check'],opening_rev=p['opening_rev'],jan_rev=p['jan_rev'])
        if pid in events:
            a=bodies[pid];b=events[pid]
            assert p['jan_rev']==a['rev'] and a['previous']==b['next_check']==p['next_check']
            flag=compare(a,b)
            row.update(group='stable_rosters',snapshot=flag,reason=a['reason'],event=b['event_check'])
            joint[flag][b['event_check']]+=1
        elif pid in links:
            x=links[pid]
            assert p['next_check']=='requires_event_replay' and p['jan_rev']==x['jan_rev']
            row.update(group='event_replay',chain=x['reason'],annual=x['result'])
            if pid in heads:
                y=heads[pid];assert y['rev']==x['path'][-1] and y['prior']==x['result']
                row.update(terminal=y['rev'],snapshot=y['decision'])
        else:row.update(group='prior_review_retained')
        notes.append(row)
    assert sum(r['in_fixed'] for r in notes)==1794
    payload=gzip.compress(b''.join(encoded(r) for r in notes),mtime=0)
    evidence=[DIAGNOSTICS,jan,js,bridge,bs]
    sources={p.name:sha(p) for p in evidence}
    doc=dict(sources=sources,script=sha(D/'queue_review29.py'),details_sha256=digest(payload),
             outside_current_candidates=True,targets=len(notes),groups=Counter(r['group'] for r in notes),
             fixed=Counter(r['group'] for r in notes if r['in_fixed']),stable=joint,
             replayed=Counter(r.get('snapshot','held') for r in notes if r['group']=='event_replay'),
             draw_allowed=False,integrated=False,eligibility_changed=False,
             limitations='Same-export checks do not independently corroborate a missing monthly payload. No later revision substituted. No held IDs entered the frame.')
    if publish:save(DETAIL,payload);save(REPORT,encoded(doc))
    assert DETAIL.read_bytes()==payload and REPORT.read_bytes()==encoded(doc)
    files=evidence+[DETAIL,REPORT,D/'queue_review29.py',D/'test_queue_review29.py',D/'archive_components29.py']
    h=bundle('queue_review29',{p.name:p for p in files},publish,STORAGE)
    print(now(),h,doc['groups'],dict(joint),doc['replayed'])
if __name__=='__main__':
    with lock('queue_review'):run(sys.argv[1:]==['--follow'])
