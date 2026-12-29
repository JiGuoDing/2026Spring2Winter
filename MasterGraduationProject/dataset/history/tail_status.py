"""Offline cross-check of active progress and immutable receipts; no file writes."""
import json,time,statistics
from collections import Counter
from base import D,P,R,sha,now

def read(name):
    return json.loads((R/(name+'.json')).read_bytes())

def snapshot():
    if not __debug__:raise RuntimeError('assertions required')
    plan=read('tail_placement3108')
    acquire=read('tail_acquisition_progress')
    review=read('tail_review3108')
    stage=read('tail_stage_progress')
    assert all(sha(R/name)==h for name,h in plan['pins'].items())
    assert all(sha(D/name)==h for name,h in plan['code'].items())
    assert all(sha(D/name)==h for name,h in review['pins']['code'].items())
    assert {i['file']:i['sha256'] for i in plan['items']}==acquire['hashes']
    pin=sha(R/'tail_placement3108.json')
    assert pin==stage['placement_sha256']==review['pins']['placement']
    active=set(stage['running'])
    done=set(stage['completed'])
    assert not active.intersection(done)
    assert len(done)==stage['verified'] and len(review['proofs'])==review['verified']
    assert len(done)+len(active)+stage['waiting']+len(stage['failures'])==stage['planned']==339
    jobs={r['job']:r for r in plan['items']}
    assert set(review['proofs'])<=jobs.keys() and done|active<=jobs.keys()
    for job,h in review['proofs'].items():
        assert sha(P/'tail29'/(job+'.proof'))==h
    for page,x in review['split'].items():assert sha(R/'tail_split3108'/(page+'.json'))==x['sha256']
    stamp=time.time()
    nodes={}
    for host in ['gpu04','gpu05']:
        here={k for k,v in jobs.items() if v['host']==host}
        checked=done & here
        durations=[stamp-(P/'tail29'/(k+'.proof')).stat().st_mtime for k in checked]
        recent=sum(0<=d<=600 for d in durations)
        remaining=len(here-checked)
        nodes[host]=dict(assigned=len(here),verified=len(checked),running=len(here & active),remaining=remaining,
            proofs_in_last_ten_minutes=recent,minutes_if_same_rate=round(remaining*10/recent,1) if recent else None)
    return dict(utc=now(),all_sources=acquire['verified'],verified=len(done),by_kind=stage['by_kind'],
        nodes=nodes,failures=stage['failures'],reviewed=review['verified'],
        review_asof=review['utc'],split=review['split_state'],flags=review['split_flags'],
        compared=review['candidates_compared'],outcomes=sum((Counter(x) for x in review['by_scope'].values()),Counter()),
        promoted=review['integrated'],draw_allowed=review['draw_allowed'])

if __name__=='__main__':print(json.dumps(snapshot(),indent=2))
