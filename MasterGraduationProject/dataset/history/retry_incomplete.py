"""One bounded catch-up pass after the initial transport worker exits, never alongside a writer."""
from health import workers
from land import *
import time
def after(script,report,progress,cmd):
    while workers().get(script):time.sleep(45)
    before=json.loads((R/report).read_bytes())
    if before['verified']==before['planned']:return
    js(P/'logs'/(script+'_before_retry.json'),before)
    if script=='next_archives':
        # Never resume partially committed jobs. A failed inspection may reuse the original receipt.
        for m in json.loads((R/'next_archives.json').read_bytes()):
            job=m['job'];host=m['host']
            if (P/'expansion'/(job+'.proof')).exists() or (P/'expansion'/(job+'.done')).exists():continue
            if job not in before['failures']:continue
            spec=shlex.quote(m['file'])
            checks=f'test ! -e shards/{job}'
            if not (P/'logs'/(host+'_source_'+job+'.json')).exists():
                checks+=f' && test ! -e inputs/{job}.json && test ! -e inputs/{spec}'
            remote(host,f'cd {ROOT} && '+checks)
    else:
        plan=json.loads((R/'partition_transfer_plan.json').read_bytes())
        for label in before['problems']:
            if (P/'logs'/('gpu04_'+label+'.json')).exists():continue
            checks=' && '.join('test ! -e '+shlex.quote('partitions/'+n) for n in plan[label])
            remote('gpu04',f'cd {ROOT} && '+checks)
    if workers().get(script):raise RuntimeError('worker already restarted')
    print(now(),script,'resuming incomplete items',flush=True)
    subprocess.run(cmd,cwd=D,check=True)
    result=json.loads((R/report).read_bytes())
    assert result['verified']==result['planned']
    print(now(),script,'completed',flush=True)
if __name__=='__main__':
    if sys.argv[1:] == ['archives']:
        python312=subprocess.check_output(['uv','python','find','3.12'],text=True).strip()
        after('next_archives','next_archive_progress.json','checked',[python312,'-u','-X','utf8','next_archives.py','--run'])
    elif sys.argv[1:]==['partitions']:
        after('stage_partitions','partition_transfer.json','passed',[sys.executable,'-u','-X','utf8','stage_partitions.py'])
    else:raise ValueError('archives | partitions')
