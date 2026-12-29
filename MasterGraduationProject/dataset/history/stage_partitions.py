"""Stage only closed, marked partitions. One serial pass over a finite input snapshot."""
from land import *
import time
def plan():
    todo={}
    for m in ('2024-12','2025-01','2025-02','2025-03'):
        todo['events_'+m]=['events/'+m+'.json','events/'+m+'.parquet']
    for d in sorted((P/'joint').glob('*.json')):
        key=d.stem
        assert len(key)==8 and key.isdecimal()
        todo['daily_'+key]=[folder+'/'+key+ext for folder in ['views','joint'] for ext in ['.json','.parquet']]+['view_keys/'+d.name]
    return todo
def verify_group(label,names):
    data={s:json.loads((P/s).read_bytes()) for s in names if s.endswith('.json')}
    for s in names:
        f=P/s
        assert not f.is_symlink() and f.resolve().is_relative_to(P.resolve())
        if s.endswith('.parquet'):
            assert f.stat().st_size==data[s[:-8]+'.json']['bytes']
    if label.startswith('daily_'):
        key=label[6:]
        v,w,k=[data[s+'/'+key+'.json'] for s in ['views','joint','view_keys']]
        event=json.loads((P/'events'/(w['day'][:7]+'.json')).read_bytes())
        assert event['sha256']==w['event_hash'] and v['sha256']==k['input_sha256']==w['traffic_hash']
        assert k['repeated_keys']==0 and k['rows']==v['rows'] and w['total_visits']==v['visits']
        assert sha(P/'joint'/(key+'.parquet'))==w['sha256']
    return {'partitions/'+s:P/s for s in names}
def run():
    fixed=R/'partition_transfer_plan.json'
    if not fixed.exists():js(fixed,plan())
    groups=json.loads(fixed.read_bytes())
    done={};problems={}
    def status():
        js(R/'partition_transfer.json',dict(utc=now(),planned=len(groups),verified=len(done),
             bytes=sum(done.values()),passed=done,problems=problems))
    status()
    for label,names in groups.items():
        try:
            files=verify_group(label,names)
            log=P/'logs'/('gpu04_'+label+'.json')
            if not log.exists():
                origin={k:(p.stat().st_size,p.stat().st_mtime_ns) for k,p in files.items()}
                send('gpu04',label,files)
                assert origin=={k:(p.stat().st_size,p.stat().st_mtime_ns) for k,p in files.items()}
            receipt=json.loads(log.read_bytes())
            assert receipt['files']==len(names) and receipt['bytes']==sum(p.stat().st_size for p in files.values())
            done[label]=receipt['bytes']
        except Exception as e:
            problems[label]=type(e).__name__+' '+str(e)[:160]
        status()
        if len(problems)>=2:break
        time.sleep(5)
    if problems:raise RuntimeError(problems)
if __name__=='__main__':run()
