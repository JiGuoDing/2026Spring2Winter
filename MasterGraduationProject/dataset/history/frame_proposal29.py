"""Join verified early evidence to each immutable cumulative checkpoint. No sample IDs are drawn."""
from base import P,R,D,sha,js,now
from history_ship29 import guard,read,DIR
from history_resolve29 import refs,ROLE,FOUND,verdict
from history_checkpoint_late29 import key
from archive_frame29 import bundle
from jan_ranges import encoded,digest,save
from sample_design import quotas
from collections import Counter
from redirect_source import classify
import base64,json,gzip,sys,time

HOME=DIR.parent
MASTER=R/'frame_proposal29_progress.json'
PINS={'admit_open29':'48b0620bbc0ce3bc9bd02f4da50dae38f4b921154c0ba670294f40e49ee67072',
      'pre_label29':'77534e3b8dc54e47a567ede9947d1fac3a5f3c866d9a1003f7805ba087670514',
      'missing_follow29':'0716525768d92d0717ee913728c3a825e2f6a53d82d007c6f46ccc7eda495d6b',
      'conflict_body29':'da5a380cd701eb8664ce0f4eebac1ac8f34f4a3c5effef42249039b9b4ce681e'}
def lines(p,h):
    assert sha(p)==h
    with gzip.open(p) as f:return list(map(json.loads,f))
def verify_storage(label,files):
    s=R/(label+'_storage.json');a=read(s)
    assert set(a['hosts'])=={'gpu04','gpu05'}
    for k,h in a['hosts'].items():
        assert h['receipt']['host']==k
        for path in files:
            assert h['receipt']['hashes']['phase2_20261225/'+label+'/'+path.name]==sha(path)
    return sha(s)
def origin():
    assert __debug__ and sha(R/'opening_roles29.json')==ROLE
    old=read(R/'opening_roles29.json')
    fixed=read(R/'opening_late29_010.json')
    assert sha(R/'opening_late29_010.json')=='4f27c58f1a3b890e76c8b37207e6c6cdd2f8385a19bbb81edbaa350fefaeced9'
    prior=[x for x in lines(DIR/'opening_late29_010.jsonl.gz',fixed['ledger_sha256']) if x['role']=='unresolved']
    data={};files=[]
    for n,pin in PINS.items():
        report=R/(n+'.json');assert sha(report)==pin
        f=HOME/(n+('_additions' if n=='admit_open29' else '')+'.jsonl.gz')
        rows=lines(f,read(report)['addition_sha256' if n=='admit_open29' else 'details_sha256'])
        data[n]={x['page_id']:x for x in rows};assert len(data[n])==len(rows)
        files.extend([report,f])
    data['static_storage']=verify_storage('admit_open29',files)
    assert len(prior)==236
    data['prior']={x['previous']['page_id']:x for x in prior}
    assert len(data['prior'])==236 and not data['prior'].keys()&data['admit_open29'].keys()
    data['targets']=refs()
    data['baseline']=old
    return data
def bucket_role(flag,kind):
    if flag not in ('logged_move','paired_creation','unique_terminal'):return 'name_review'
    return {'no_directive':'ordinary_version','direct':'redirect_version','qualified':'redirect_version'}.get(kind,'directive_review')
def relabel(x,pre,t,checkpoint):
    e=x['evidence'];volume=e['volume'];path=FOUND/('%03d.json.gz'%volume)
    assert volume<=checkpoint['through']
    validation=DIR/'validation'/('%03d.json'%volume)
    assert sha(validation)==checkpoint['proofs'][str(volume)]
    assert read(validation)['observation']==sha(path)
    data=json.loads(gzip.decompress(path.read_bytes()))
    r,=[z for z in data['records'] if z['rev']==e['rev']]
    assert verdict(t,r,True)=='snapshot_label_differs' and r['sha256']==e['payload_sha256']
    raw=gzip.decompress(base64.b64decode(r['content'],validate=True))
    # Determine the role from this exact historical revision; the later XML label is not the historic label.
    return bucket_role(pre['status'],classify(raw.decode('utf8'))[0])
def reconcile(data,ledger,checkpoint):
    assert len(ledger)==len({x['previous']['page_id'] for x in ledger})==431
    answer=[];moved=Counter()
    for x in ledger:
        r=x['previous'];p=r['page_id'];finding=x['finding']
        if p not in data['prior']:continue
        assert data['prior'][p]['previous']==r
        if p in data['conflict_body29']:
            z=data['conflict_body29'][p]
            assert z['rev']==r['rev'] and z['kind']=='no_directive' and z['monthly_event_owner']!=p
            assert finding=='prior_conflict'
            role='body_verified_owner_disputed';evidence=z['ownership']
        elif p in data['missing_follow29']:
            z=data['missing_follow29'][p]
            assert z['rev']==r['rev']
            evidence=z['pre_status']
            role='missing_body' if finding in ('outside_available_ranges','page_not_in_owner_volume','revision_not_in_owner_volume') else 'pending_volume'
            if finding not in ('awaiting_volume','outside_available_ranges','page_not_in_owner_volume','revision_not_in_owner_volume'):
                role='new_evidence_needs_review'
        else:
            z=data['pre_label29'][p]
            assert z['rev']==r['rev']
            evidence=z['status']
            role={'exact_ordinary_body':'ordinary_version','exact_redirect':'redirect_version',
                'awaiting_volume':'pending_volume'}.get(finding,'additional_review')
            if finding=='snapshot_label_differs':
                role=relabel(x,z,data['targets'][p],checkpoint);moved[role]+=1
        answer.append(dict(page_id=p,rev=r['rev'],evidence=evidence,strict=finding,proposal=role,cell=key(r)))
    assert len(answer)==236
    return answer,moved
def trial(ledger,additions,checkpoint,baseline):
    old={tuple(r['key']):r['population'] for r in checkpoint['strata']}
    previous={tuple(r['key']):r['quota'] for r in checkpoint['strata']}
    assert quotas(old,1000000)==previous and len(old)==75
    plus=Counter(tuple(r['cell']) for r in additions)
    extra_redirects=Counter(tuple(r['cell']) for r in ledger if r['proposal']=='redirect_version' and r['strict']!='exact_redirect')
    assert plus.keys()<=old.keys() and extra_redirects.keys()<=old.keys()
    counts={k:n+plus[k]-extra_redirects[k] for k,n in old.items()}
    assert sum(counts.values())==6945523-checkpoint['roles']['redirect_evidence']+len(additions)-sum(extra_redirects.values())
    q=quotas(counts,1000000)
    review=Counter(tuple(x['cell']) for x in ledger if x['proposal'] not in ('ordinary_version','redirect_version'))
    for c in baseline['cells']:review[key(c)]+=c['ordinary_with_event_difference']
    assert sum(review.values())==265+sum(x['proposal'] not in ('ordinary_version','redirect_version') for x in ledger)
    delta={k:q[k]-previous[k] for k in old}
    rows=[dict(cell=k,proposed=counts[k],added=plus[k],new_redirects=extra_redirects[k],previous_quota=previous[k],
               trial_quota=q[k],delta=delta[k],prior_or_active_review=review[k]) for k in sorted(counts)]
    return dict(conditional_population=sum(counts.values()),unknown_heat_population=sum(v for k,v in counts.items() if k[2]==-1),
        quota=sum(q.values()),unknown_heat_quota=sum(v for k,v in q.items() if k[2]==-1),
        cells_changed=sum(bool(v) for v in delta.values()),seats_reassigned=sum(max(0,v) for v in delta.values()),
        unresolved_or_prior_flags=sum(review.values()),rows=rows)
def publish(n,data,write):
    tag='opening_late29_%03d'%n;label='frame_proposal29_%03d'%n;path=R/(tag+'.json')
    checkpoint=read(path);ledger=DIR/(tag+'.jsonl.gz')
    assert checkpoint['through']==n and checkpoint['opening']==ROLE
    signature=verify_storage(tag,[path,ledger])
    decisions,moved=reconcile(data,lines(ledger,checkpoint['ledger_sha256']),checkpoint)
    counter=Counter(x['proposal'] for x in decisions)
    raw=gzip.compress(b''.join(map(encoded,decisions)),mtime=0)
    details=DIR/(label+'.jsonl.gz');report=R/(label+'.json')
    doc=dict(stage=tag,checkpoint_sha256=sha(path),checkpoint_storage=signature,static_storage=data['static_storage'],
        script=sha(D/'frame_proposal29.py'),details_sha256=digest(raw),rows_checked=len(decisions),
        counter=counter,strict_remainder=checkpoint['roles']['unresolved'],recovered_from_label_review=moved,
        pending=sum(v for k,v in counter.items() if k not in ('ordinary_version','redirect_version')),
        additions=len(data['admit_open29']),trial=trial(decisions,list(data['admit_open29'].values()),checkpoint,data['baseline']),
        integrated=False,membership_changed=False,draw_allowed=False,sample_drawn=False,
        limits='Conditional addition and redirect separation only. Retain unresolved in trial denominators. Neither complete history nor final eligibility established. Old 265 flags remain visible separately.')
    if write:save(details,raw);save(report,encoded(doc))
    assert details.read_bytes()==raw and report.read_bytes()==encoded(doc)
    files=[details,report,D/'frame_proposal29.py',D/'test_frame_proposal29.py']
    sign=bundle(label,{p.name:p for p in files},write,R/(label+'_storage.json'))
    print(now(),label,counter,moved,doc['trial']['seats_reassigned'],sign,flush=True)
    return dict(report=label,through=n,sha256=sha(report),storage=sign,utc=now(),closed=n==92,draw_allowed=False)
def follow():
    data=origin();start=time.monotonic()
    n=read(MASTER)['through'] if MASTER.exists() else 0
    while n<92:
        upstream=read(R/'history_checkpoint_late29_progress.json')
        if upstream['through']>n:
            n=upstream['through'];js(MASTER,publish(n,data,True))
        elif time.monotonic()-start>21600:raise TimeoutError('check read receipts')
        else:time.sleep(15)
if __name__=='__main__':
    if sys.argv[1:]==['--follow']:
        with guard('proposals'):follow()
    else:publish(int(sys.argv[1]),origin(),False)
