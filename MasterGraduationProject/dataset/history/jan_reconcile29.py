"""Add confirmed January evidence only after storage. Never modify the 3108 baseline."""
import time,sys,io,gzip,json
from collections import Counter
from candidate_merge29 import FRAME,REPORT,bound,assess,HOME
from jan_publish29 import inputs,ACKS,STATE as STORED,VERIFIED,PINS,FROZEN,RAW,_receipt,frozen,lock,CODE
from jan_download29 import STATE as RETRIEVED
from jan_ranges import save,read,encoded,sha,D,R,now
from jan_repair_verify import load_targets
from base import js

PROGRESS=R/'jan_reconcile29_progress.json'
FINAL=R/'jan_reconcile29.json'
RESULT=HOME/'jan_reconcile29.jsonl.gz'
REFERENCE='2c175f7a8dc528ec820230abf9f31c8acf83407bf3ea6edd71287431ff394b36'

def load_reference():
    assert sha(REPORT)==REFERENCE
    ledger=read(REPORT)
    assert sha(FRAME)==ledger['overlay_sha256'] and ledger['script']==sha(D/'candidate_merge29.py')
    with gzip.open(FRAME,'rb') as src:
        expected={r['page_id']:r['rev'] for r in map(json.loads,src) if r['assessment']=='pending_january'}
    targets=load_targets()
    assert len(expected)==30997 and expected=={k:v['rev'] for k,v in targets.items()}
    data=bound()
    refs={r[0]:dict(zip(data['columns'],r,strict=True)) for r in data['rows'] if r[0] in expected}
    assert expected=={k:v['rev'] for k,v in refs.items()}
    return refs,targets,ledger

def audit(p,target,row):
    for name in ('page_id','rev','nbytes','ts','parent','title_source'):
        if target[name]!=row[name]:raise ValueError('source binding: '+name)
    if row['block']!=target['start'] or p['page_id']!=row['page_id'] or p['rev']!=row['rev']:
        raise ValueError('ID, version or offset drift')
    if row['verified'] is not True:
        if row['reason']=='ok':raise ValueError('invalid reason')
        return 'source_'+row['reason']
    if row['reason']!='ok' or len(row['raw_sha256'])!=64:raise ValueError('evidence missing')
    if target.get('expected_digest') and (not row['event_digest_verified'] or row['digest']!=target['expected_digest']):
        raise ValueError('event digest mismatch')
    # One revision in this snapshot, also required to equal the pinned opening revision.
    return assess(p,dict(row,ties=1))

def records(job,h,verified,download):
    key=job['key']
    p=ACKS/(key+'.json');assert sha(p)==h
    ack=read(p)
    files=inputs(job,verified)
    assert sha(files['index.json'])==download
    expected=dict(host=job['host'],key=key,files={k:[v.stat().st_size,sha(v)] for k,v in files.items()})
    assert ack==_receipt(expected,ack['manifest'])
    return read(files['records.json'])['rows']

def run(follow):
    if not __debug__:raise RuntimeError('assertions required')
    jobs={j['key']:j for j in frozen()}
    refs,targets,ledger=load_reference()
    proofs={};seen={};hosts=Counter();stats=Counter();fixed=Counter()
    start=time.monotonic()
    while True:
        stored=read(STORED);verified=read(VERIFIED);download=read(RETRIEVED)
        assert FROZEN==stored['plan']==verified['plan']==download['plan']
        assert verified['pins']==PINS and stored['scripts']==CODE
        if not proofs.items()<=stored['proofs'].items():raise RuntimeError('storage state changed')
        assert stored['proofs'].keys()<=verified['receipts'].keys()<=download['receipts'].keys()<=jobs.keys()
        for key,h in sorted(stored['proofs'].items()):
            if key in proofs:continue
            job=jobs[key]
            for r in records(job,h,verified['receipts'][key],download['receipts'][key]):
                pid=r['page_id'];assert pid not in seen and targets[pid]['xml']==job['xml']
                k=audit(refs[pid],targets[pid],r)
                hosts[job['host']]+=1;stats[k]+=1
                if refs[pid]['cohort'] in ('reviewed','guard','restored'):fixed[k]+=1
                seen[pid]=dict(page_id=pid,rev=r['rev'],batch=key,host=job['host'],offset=r['block'],
                               assessment=k,verified=r['verified'],source_reason=r['reason'],title_source=r['title_source'])
            proofs[key]=h
            start=time.monotonic()
        n=ledger['checked_same_frame']+stats['text_checked']
        closed=stored['closed'] and verified['closed'] and download['closed']
        assert len(seen)==sum(stored['pages_by_host'].values()) and hosts==stored['pages_by_host']
        summary=dict(frame_sha256=REFERENCE,plan=FROZEN,proofs=proofs,script=sha(D/'jan_reconcile29.py'),
            archived_batches=len(proofs),validated=len(seen),by_host=hosts,by_assessment=stats,
            additional_review_cohorts=fixed,targets=30997,pending=30997-len(seen),checked_same_frame=n,
            fixed_denominator=ledger['fixed_denominator'],still_to_explain=ledger['fixed_denominator']-n,
            membership_changed=False,closed=closed,integrated=False,draw_allowed=False,full_history=False)
        if closed:
            assert proofs.keys()==jobs.keys() and seen.keys()==refs.keys() and len(seen)==30997
            assert not stored['errors'] and not verified['block_errors'] and not download['failures']
            assert sum(r['verified'] for r in seen.values())==verified['verified_pages']
            raw=b''.join(encoded(seen[k]) for k in sorted(seen))
            save(RESULT,gzip.compress(raw,compresslevel=4,mtime=0))
            assert gzip.decompress(RESULT.read_bytes())==raw
            summary['details_sha256']=sha(RESULT)
            save(FINAL,encoded(summary))
        print(now(),len(proofs),len(seen),dict(stats),n,flush=True)
        if follow:js(PROGRESS,dict(summary,utc=now()))
        if closed or not follow:return
        if time.monotonic()-start>5400:raise TimeoutError('no new stored evidence in 90 minutes')
        time.sleep(45)

if __name__=='__main__':
    if sys.argv[1:]==['--follow']:
        with lock('reconcile'):run(True)
    else:run(False)
