"""Run our source inspector on the existing archive host without creating remote files."""
from base import *
import subprocess,gzip
def run():
    dest=P/'text/redirects.tsv.gz'
    if dest.exists():raise FileExistsError(dest)
    tmp=dest.with_suffix(f'.{os.getpid()}.part')
    code=(D/'redirect_source.py').read_bytes()
    local=P/'full_history'
    with tmp.open('xb') as out:
        if local.is_dir():
            for record in json.loads((D/'gpu05_sources.json').read_bytes())['files']:
                path=local/record['name']
                assert path.stat().st_size==record['bytes'] and sha(path)==record['sha256']
                if not (local/(path.name[:-7]+'.json')).exists():
                    raise FileNotFoundError('stage the matching .7z.json metadata beside each SQLite archive')
            subprocess.run([sys.executable,'-B',str(D/'redirect_source.py')],cwd=local,stdout=out,check=True)
        elif '--source-gpu05' in sys.argv:
            subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=10','gpu05',
               'cd /data1/jgd/workplace/agent_trace_dataset/phase2_20261225/legacy && nice python3 -B -'],input=code,stdout=out,check=True)
        else:raise FileNotFoundError('full_history missing; source host requires --source-gpu05')
    with gzip.open(tmp,'rb') as f:
        n=sum(1 for line in f if line.count(b'\t')==10)
    expected=sum(x['counts']['total']-x['counts']['future'] for x in json.loads((R/'week_verified.json').read_bytes())['archives'])
    assert n==expected,(n,expected)
    tmp.rename(dest)
    js(P/'text/redirects.json',dict(records=n,sha256=sha(dest),parser=hashlib.sha256(code).hexdigest()))
    print('verified',n)
if __name__=='__main__':run()
