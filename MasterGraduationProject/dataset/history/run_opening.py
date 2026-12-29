"""Wait for audited roster files, launch in isolated server directory and retrieve the receipt."""
from land import *
import time
from store_coverage import read
def run(label):
    assert label.isalnum()
    path=R/'jan23/roster_storage.json'
    for _ in range(240):
        if path.is_file() and read(path)['verified']==8:break
        time.sleep(15)
    else:raise TimeoutError('January roster upload')
    files={'method/'+label+'/'+n:D/n for n in ('opening_life.py','node_opening.py')}
    tag=label+'_code'
    if not (P/'logs'/('gpu04_'+tag+'.json')).exists():send('gpu04',tag,files)
    assert read(P/'logs'/('gpu04_'+tag+'.json'))['hashes']=={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    cmd=f'cd {ROOT} && test ! -e {label} && test ! -e method/{label}/run.log && (umask 022; nohup nice -n 15 /data1/jgd/software/miniconda3/bin/python -Bu method/{label}/node_opening.py {label} >method/{label}/run.log 2>&1 </dev/null & echo $!)'
    pid=remote('gpu04',cmd,stdout=subprocess.PIPE).stdout.decode().strip()
    assert pid.isdigit()
    print(now(),pid,flush=True)
    for _ in range(150):
        time.sleep(10)
        try:
            line=remote('gpu04',f'cd {ROOT} && tail -1 method/{label}/run.log',stdout=subprocess.PIPE).stdout.decode().strip()
        except subprocess.CalledProcessError:continue
        if line.startswith('{"report"'):
            data=json.loads(line)
            assert data['report']['source_code']==sha(D/'node_opening.py')
            js(R/(label+'.json'),dict(utc=now(),host='gpu04',pid=pid,**data))
            print(now(),data['report']['outcomes'],flush=True)
            return
        print(now(),line[:200],flush=True)
        if 'Error' in line or 'Exception' in line:raise RuntimeError(line[:200])
    raise TimeoutError(label)
if __name__=='__main__':run(sys.argv[1])
