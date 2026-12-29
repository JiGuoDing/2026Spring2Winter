"""Cross-check each future signed proposal as soon as it becomes available."""
from base import R,js,now,sha
from history_ship29 import guard,read
from frame_proposal29 import MASTER
from check_union29 import run
import time,sys
STATE=R/'check_union29_progress.json'
def follow():
    assert __debug__
    start=time.monotonic()
    n=read(STATE)['through'] if STATE.exists() else 60
    while n<92:
        marker=read(MASTER)
        if marker['through']>n:
            n=marker['through']
            assert n in (80,92) and marker['sha256']==sha(R/(marker['report']+'.json'))
            report='check_union29_%03d'%n
            run(n,True)
            js(STATE,dict(utc=now(),through=n,report=report,proposal=marker['sha256'],summary=sha(R/(report+'.json')),
                          storage=sha(R/(report+'_storage.json')),closed=n==92,draw_allowed=False))
        elif time.monotonic()-start>22500:
            raise TimeoutError('check signed frame progress')
        else:time.sleep(30)
if __name__=='__main__':
    assert sys.argv[1:]==['--follow']
    with guard('union'):follow()
