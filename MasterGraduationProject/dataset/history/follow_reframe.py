"""Follow the existing continuous checkpoints. Add the priority ranges exactly once."""
from audit_reframe import check,get,js,now,R
from run_held import retry
import sys,time
def main():
    validated={}
    for _ in range(4320):
        for n in (180,204,228):
            if not (R/f'adjust{n}.json').is_file():break
            if n in validated:continue
            for kind in ('reframe','compareframe'):
                tag=f'{kind}{n}'
                if not (R/(tag+'.json')).is_file():retry(kind,tag,n)
            validated[n]=check(n)
        n=max(validated)
        status=get('adjusted_status')
        hist=get('latest_progress')
        task=get('health')
        payload=dict(utc=now(),continuous=n,additional=[229,230],
           manifest=get('reframe'+str(n))['manifest'],after_opening_disagreements=get('compareframe'+str(n))['report']['contradictions'],
           **validated[n],months=hist['months'],through=hist['through'],background_utc=status['utc'],
           batches=status['batches'],health_time=task['utc'],health_problems=task['problems'])
        js(R/'reframe_status.json',payload)
        if n==228 or '--follow' not in sys.argv:return
        time.sleep(60)
    raise TimeoutError('inspect background workers')
if __name__=='__main__':main()
