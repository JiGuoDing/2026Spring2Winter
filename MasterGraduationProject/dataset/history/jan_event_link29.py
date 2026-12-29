"""Join January body receipts to retrospective history without changing the opening frame."""
from collections import Counter,defaultdict
from jan_ownership29 import DETAIL,FINAL as MONTHLY,STATUS as MSTATUS,CHECK,REFERENCE,ROSTERS
from jan_reconcile29 import FINAL as CONFIRMED,RESULT,PROGRESS
from jan_ranges import WORK,D,R,read,encoded,save,sha,gzip,json,now,time,sys
from jan_download29 import RAW,FROZEN,lock
from jan_publish29 import ACKS
from base import js
from land import send,ROOT,P
from tail_frame_store29 import execute
import hashlib

STATE=R/'jan_event_link29_progress.json'
FINAL=R/'jan_event_link29.json'
DETAILS=WORK/'jan_event_link29.jsonl.gz'
STORAGE=R/'jan_event_link29_storage.json'

def decide(record,row):
    if (record['page_id'],record['rev'])!=(row['page_id'],row['rev']):raise ValueError('binding mismatch')
    if not record['verified']:return 'snapshot_not_verified'
    events=row['events']
    if len(events)!=1:return 'nonunique_or_absent_event'
    e=events[0]
    if e['rev']!=record['rev']:raise ValueError('event mismatch')
    if record['page_id']!=e['page_id']:return 'owner_differs'
    if e['nbytes'] is None or not e['content_hash']:return 'event_incomplete'
    if (record['ts'],record['parent'],record['nbytes'],record['digest'])!=(e['ts'],e['parent'] or 0,e['nbytes'],e['content_hash']):
        return 'payload_differs'
    if row['finding']=='owner_matches_title_or_namespace_differs':return 'check_name_or_namespace_change'
    if row['finding']!='same_owner_name_and_metadata':return 'other_review'
    return 'same_revision_owner_metadata_and_digest'

def archive():
    label='jan_event_link29'
    files=[ROSTERS,DETAIL,MONTHLY,FINAL,DETAILS,D/'jan_ownership29.py',D/'jan_event_link29.py',D/'tail_two_rosters29.py']
    files={label+'/'+p.name:p for p in files}
    hashes={'phase2_20261225/'+k:sha(p) for k,p in files.items()}
    h=hashlib.sha256(''.join(v+'  '+k+'\n' for k,v in sorted(hashes.items())).encode()).hexdigest()
    hosts={}
    for host in ('gpu04','gpu05'):
        path=P/'logs'/(host+'_'+label+'.json')
        if not path.exists():
            assert not STORAGE.exists()
            assert execute(host,"""p=root/args
assert not p.exists() and not p.is_symlink() and not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
print(shutil.disk_usage(root).free)""",label)>10**12+sum(p.stat().st_size for p in files.values())
            send(host,label,files)
        ack=read(path)
        assert ack['hashes']==hashes and ack['host']==host
        assert execute(host,"""assert digest(root.parent/args['manifest'])==args['digest']
assert {p.relative_to(root.parent).as_posix():digest(p) for p in (root/args['label']).iterdir()}==args['hashes']
print('true')""",dict(manifest=ack['manifest'],digest=h,label=label,hashes=hashes))
        hosts[host]=ack
    save(STORAGE,encoded(dict(hosts=hosts,manifest_sha256=h,draw_allowed=False,integrated=False)))

def run(follow):
    if not __debug__:raise RuntimeError('assertions required')
    assert sha(ROSTERS)==REFERENCE
    history={};loaded={};seen={};proofs={};matched={}
    start=time.monotonic()
    while True:
        m=read(MSTATUS);s=read(PROGRESS)
        assert s['plan']==FROZEN and m['script']==sha(D/'jan_ownership29.py')
        for f in sorted(CHECK.glob('????-??.json')):
            if f.stem in loaded:continue
            d=read(f)
            assert d['bind']['script']==m['script'] and d['bind']['month']==f.stem
            assert hashlib.sha256(encoded(d['rows'])).hexdigest()==d['rows_sha256']
            for row in d['rows']:
                pid=row['page_id'];assert pid not in history
                history[pid]=row
            loaded[f.stem]=sha(f)
        for k,h in sorted(s['proofs'].items()):
            if k in proofs:
                assert proofs[k]==h
                continue
            p=ACKS/(k+'.json')
            assert sha(p)==h
            r=RAW/k/'records.json'
            assert sha(r)==read(p)['hashes']['records.json']
            for rec in read(r)['rows']:
                pid=rec['page_id'];assert pid not in seen
                seen[pid]=rec
            proofs[k]=h
        assert proofs==s['proofs']
        for pid in history.keys()&seen.keys()-matched.keys():
            matched[pid]=decide(seen[pid],history[pid])
        stats=Counter(matched.values())
        good='same_revision_owner_metadata_and_digest'
        info=dict(archived_and_reconciled=len(seen),event_lookup=len(history),compared=len(matched),
                  findings=stats,review_required=len(matched)-stats[good],expected=30997,
                  closed=False,draw_allowed=False,integrated=False)
        print(now(),info,flush=True)
        if follow:js(STATE,dict(info,utc=now()))
        if not follow:return
        if m['closed'] and s['closed']:break
        if time.monotonic()-start>86400:raise TimeoutError('waiting for both inputs')
        time.sleep(60)
    assert len(matched)==30997 and seen.keys()==history.keys()==matched.keys()
    assert loaded==read(MONTHLY)['proofs'] and proofs==read(CONFIRMED)['proofs']
    assert sha(DETAIL)==read(MONTHLY)['detail_sha256'] and sha(RESULT)==read(CONFIRMED)['details_sha256']
    with gzip.open(DETAIL,'rb') as f:
        assert {r['page_id']:r for r in map(json.loads,f)}==history
    with gzip.open(RESULT,'rb') as f:
        prior={r['page_id']:r for r in map(json.loads,f)}
    assert prior.keys()==matched.keys()
    by_prior=defaultdict(Counter);out=[]
    for pid,k in sorted(matched.items()):
        r=prior[pid];assert r['rev']==seen[pid]['rev']
        by_prior[r['assessment']][k]+=1
        out.append(encoded(dict(page_id=pid,rev=r['rev'],batch=r['batch'],prior=r['assessment'],
            event_check=k,early_body_sha1=seen[pid]['digest'],event_origin=history[pid]['finding'])))
    raw=b''.join(out)
    save(DETAILS,gzip.compress(raw,mtime=0))
    assert gzip.decompress(DETAILS.read_bytes())==raw
    info.update(closed=True,by_prior=by_prior,script=sha(D/'jan_event_link29.py'),details_sha256=sha(DETAILS),
        monthly_sha256=sha(MONTHLY),reconciliation_sha256=sha(CONFIRMED),
        limits='Different historical owners or names need a timeline check. Even full matches do not decide sample eligibility.')
    save(FINAL,encoded(info))
    archive()
    js(STATE,dict(info,utc=now()))

if __name__=='__main__':
    if sys.argv[1:]==['--follow']:
        with lock('link'):run(True)
    else:run(False)
