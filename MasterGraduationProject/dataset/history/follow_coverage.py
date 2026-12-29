"""One writer for all follow-up checks after the 324 archive reference."""
from audit_guarded import follow,check,get,R,time
from follow_reviews import extra
from review_status import publish
from run_evidence import MONITORED_ENDS,QUEUE_WAIT_SECONDS
import sys
def prior_batch():
    return next((end for end in (*reversed(MONITORED_ENDS),900,756,612,468) if f'--after{end}' in sys.argv),324)
def checkpoints(prior):
    last=MONITORED_ENDS.get(prior,prior+144)
    return range(prior+24,last+1,24)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('coverage checks require assertions')
    prior=prior_batch()
    if prior>324:
        for _ in range(QUEUE_WAIT_SECONDS//30 if prior>=1908 else 1440):
            if get('review_status')['continuous']>=prior:break
            time.sleep(30)
        else:raise TimeoutError('prior eligibility publication')
    for n in checkpoints(prior):
        if (R/f'review_status{n}.json').exists():continue
        assert get('review_status')['continuous']==n-24
        if get('guarded_status')['continuous']<n:follow(n)
        assert get('guarded_status')['continuous']==n
        extra(n)
        publish(n)
