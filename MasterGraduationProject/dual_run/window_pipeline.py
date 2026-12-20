"""Profile the three offline jobs, running each only after its input has passed."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from window_db import HERE,save,sha

def usage(pid):
    p=Path('/proc')/str(pid)
    try:
        rss=int((p/'status').read_text().split('VmRSS:')[1].split()[0])
        return rss+sum(usage(int(c)) for c in (p/'task'/str(pid)/'children').read_text().split())
    except (OSError,IndexError):
        return 0


def run(task,folder):
    start=time.time()
    job=subprocess.Popen([sys.executable,'-B','-u',task+'.py',folder])
    samples=[]
    while job.poll() is None:
        samples.append([round(time.time()-start,2),usage(job.pid),shutil.disk_usage(HERE).free])
        time.sleep(2)
    record=dict(task=task,started=start,seconds=time.time()-start,program=sha(HERE/(task+'.py')),
         code=job.returncode,columns=['seconds','tree_rss_KiB','free_bytes'],samples=samples)
    save(HERE/(folder+'_'+task+'.json'),record)
    if job.returncode:
        raise SystemExit(job.returncode)


if __name__=='__main__':
    f=sys.argv[1]
    assert f.isidentifier() and not (HERE/f).exists()
    choice=json.loads((HERE/'workload_lock.json').read_bytes())
    assert sha(HERE/('pilot'+choice['selected']+'.sqlite'))==choice['pilot_sha']
    assert sha(HERE/'templates.json')==choice['template_sha'] and sha(HERE/'window_db.py')==choice['builder']
    for task in ('window_snapshots','window_oracle','window_dimensions'):
        run(task,f)
    print('COMPLETE')
