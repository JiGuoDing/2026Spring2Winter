"""Publish only validated adjusted versions. Keep progress on transport and on membership separate."""
from run_held import retry,read,R,P,now,time,sys,js
from audit_adjusted import validate
from health import workers
from pathlib import Path
def live():
    current=132
    for end in range(156,229,24):
        if (R/f'adjust{end}.json').exists():current=end
    v=validate(current)
    batches={}
    for first in range(133,206,24):
        label=f'ranges_{first:03}_{first+23:03}'
        if not (R/(label+'.json')).exists():break
        plan=read(R/(label+'.json'))
        ack=R/f'xml{first+23}_months18_storage.json'
        progress=R/(label+'_progress.json')
        state=read(progress) if progress.exists() else {'failures':{}}
        ready=[]
        for ref in plan:
            key=ref['job']
            stem=P/'expansion'/key
            if not stem.with_suffix('.proof').is_file():continue
            proof=read(stem.with_suffix('.proof'))
            done=read(stem.with_suffix('.done'))
            assert proof['job']==key and proof['sha256']==ref['sha256'] and proof['counts']==done['summary']
            assert proof['host']==done['ack']['host']==ref['host']
            assert proof['receipt']==Path(done['ack']['manifest']).name
            ready.append(key)
        if ack.exists():assert len(ready)==24 and len(read(ack))==3
        batches[label]=dict(proofs=len(ready),catalog=ack.exists(),remaining=[x['job'] for x in plan if x['job'] not in ready],
            pending_errors=sorted(set(state['failures'])-set(ready)))
    health=read(R/'health.json')
    result=dict(utc=now(),adjusted_checkpoint=current,adjusted_manifest=read(R/f'adjust{current}.json')['manifest'],
        sample_drawn=False,draw_allowed=False,expected_checked_if_uniform=v['expected_checked_if_uniform'],
        candidate_rows=v['rows'],bodies=v['bodies'],disputes=v['disputes'],groups=v['groups'],quota_sum=v['quota_sum'],
        metadata=get_total(),raw_on_gpu05=read(R/'jan_stubs_storage.json')['verified'],
        batches=batches,months=read(R/'latest_progress.json')['months'],through=read(R/'latest_progress.json')['through'],
        health_time=health['utc'],health_problems=health['problems'])
    js(R/'adjusted_status.json',result)
    return current
def get_total():return read(R/'snapshot_storage.json')['main']
def main():
    for _ in range(4320):
        current=live()
        if '--follow' not in sys.argv or current>=228:return
        n=current+24
        if (R/f'xml{n}_months18_storage.json').exists():
            if n==156 and not (R/'coverage156.json').exists() and workers().get('follow_evidence'):
                time.sleep(60)
                continue
            for kind in ['refresh','ancestry','lineage','unlinked','timeline','superseded','paircheck','adjust']:
                tag=f'{kind}{n}'
                if not (R/(tag+'.json')).exists():
                    print(now(),tag,flush=True)
                    retry(kind,tag,n)
            continue
        time.sleep(60)
    raise TimeoutError('inspect archive jobs')
if __name__=='__main__':main()
