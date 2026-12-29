"""Start a single CPU worker under the dedicated root. Read actual daily receipts, not partial outputs."""
from run_evidence import *
import time
label='scopeDays72'
def start():
    scope=read(R/'scope72.json')['report']['sha256']
    assert len(scope)==64 and scope.isalnum()
    key=label+'_code'
    p=D/'node_scope_days.py'
    path='method/'+label+'/'+p.name
    if not (P/'logs'/('gpu04_'+key+'.json')).is_file():
        send('gpu04',key,{path:p})
    assert read(P/'logs'/('gpu04_'+key+'.json'))['hashes']['phase2_20261225/'+path]==sha(p)
    log=f'method/{label}/run.log'
    cmd=f'cd {ROOT} && test ! -e {label} && test ! -e {log} && (umask 022; nohup nice -n 15 /data1/jgd/software/miniconda3/bin/python -Bu {path} {scope} >{log} 2>&1 </dev/null & echo $!)'
    pid=remote('gpu04',cmd,stdout=subprocess.PIPE).stdout.decode().strip()
    assert pid.isdigit()
    js(R/(label+'_worker.json'),dict(pid=int(pid),utc=now(),scope=scope,script=sha(p),log=log))
    print(now(),pid,flush=True)
def inspect():
    config=read(R/(label+'_worker.json'))
    py="""import json
from pathlib import Path
p=Path('scopeDays72')
stats={k.stem:json.loads(k.read_bytes()) for k in p.glob('????????.json') if list(Path('.').glob('UPLOAD_SHA256_*_scopeDays72_'+k.stem+'.txt'))}
print(json.dumps(dict(alive=Path('/proc/%d').is_dir(),days=stats)))"""%config['pid']
    result=json.loads(remote('gpu04',f'cd {ROOT} && python3 -B -',input=py.encode(),stdout=subprocess.PIPE).stdout)
    all_days=[(date(2024,12,2)+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
    stats=result['days']
    assert set(stats)<=set(all_days)
    for day,rec in stats.items():
        assert rec['day']==day and rec['scope']==config['scope'] and rec['same_title']<=rec['id_visits']
        assert rec['id_visits']==sum(x[2] for x in rec['by_cohort'])
    result.update(utc=now(),verified=len(stats),pending=sorted(set(all_days)-set(stats)),scope=config['scope'],
        sample_drawn=False,ready_for_aggregation=len(stats)==60)
    js(R/(label+'.json'),result)
    print(now(),result['alive'],len(stats),flush=True)
    return result
if __name__=='__main__':
    if '--start' in sys.argv:start()
    for i in range(1560):
        try:
            r=inspect()
            if not r['alive'] or r['ready_for_aggregation'] or '--follow' not in sys.argv:break
        except subprocess.CalledProcessError as ex:
            if ex.returncode!=255 or '--follow' not in sys.argv:raise
        time.sleep(120)
