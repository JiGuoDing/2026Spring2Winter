"""Read-only ETA by actually received bytes. Never infer body or sample readiness from transfers."""
from datetime import datetime,timezone
from jan_download29 import frozen,STATE,RAW,FROZEN
from jan_publish29 import STATE as STORED,VERIFIED
from jan_reconcile29 import PROGRESS
from jan_ranges import read,sha,R
import json

def status():
    now=datetime.now(timezone.utc)
    jobs={j['key']:j for j in frozen()}
    m=read(PROGRESS);s=read(STORED);v=read(VERIFIED);d=read(STATE)
    assert m['plan']==s['plan']==v['plan']==d['plan']==FROZEN
    assert m['proofs'].items()<=s['proofs'].items()
    assert s['proofs'].keys()<=v['receipts'].keys()<=d['receipts'].keys()<=jobs.keys()
    times=[]
    for name,h in d['receipts'].items():
        path=RAW/name/'index.json'
        assert sha(path)==h
        doc=read(path)
        times.append((datetime.fromisoformat(doc['utc']),sum(t['bytes'] for t in doc['transfers'])))
    times.sort()
    left=[sp for k,j in jobs.items() if k not in d['receipts'] for sp in j['spans'] if not sp.get('cached')]
    todo=sum(sp['end']-sp['start']+1 for sp in left if sp['end'] is not None)
    unknown=sum(sp['end'] is None for sp in left)
    assert sum(b for _,b in times)==d['counts']['received']
    recent={}
    for n in [8,12,18,24]:
        if len(times)<=n:continue
        elapsed=(now-times[-n-1][0]).total_seconds()
        if elapsed>0:
            rate=sum(b for _,b in times[-n:])/elapsed
            if rate>0:recent[n]=dict(MB_per_second=round(rate/1e6,3),minutes_for_known_ranges=round(todo/rate/60,1))
    extra={}
    for source,fields in [('jan_ownership29_progress',('processed','months','counts','closed','utc')),
                          ('jan_event_link29_progress',('compared','review_required','findings','closed','utc'))]:
        path=R/(source+'.json')
        if path.is_file():
            doc=read(path)
            extra[source]={k:doc[k] for k in fields}
    return dict(utc=now.isoformat(),download_batches=len(times),expected=len(jobs),received=d['counts']['received'],
        seconds_since_last_receipt=round((now-times[-1][0]).total_seconds()) if times else None,
        remaining_known_bytes=todo,remaining_unknown_tails=unknown,recent_complete_batches=recent,
        verified=v['reasons'],stored_by_host=s['pages_by_host'],reconciled=m['by_assessment'],pending=m['pending'],
        fixed_frame=[m['checked_same_frame'],m['fixed_denominator']],errors=[d['failures'],v['block_errors'],s['errors']],
        joint_storage_report=(R/'jan_joint29_storage.json').is_file(),event_audit=extra,
        event_storage_report=(R/'jan_event_link29_storage.json').is_file(),draw_allowed=False)

if __name__=='__main__':print(json.dumps(status(),indent=2))
