from pathlib import Path
from datetime import date,datetime,timedelta,timezone
import csv,json,sys,hashlib,os,shutil
D=Path(__file__).resolve().parent
P=D/'private'
T=D.parent/'unified_timeline'
A=D.parents[1]/'design/research/public_data_audit_20261224'
R=D/'results'
for f in [P,R,P/'raw',P/'logs',P/'views',P/'events',P/'text',P/'db',P/'tmp']:
    f.mkdir(exist_ok=True)
sys.path.append(str(A/'.deps'))
def db(path=':memory:',threads=2,limit='1400MB',ro=False):
    import duckdb
    c=duckdb.connect(str(path),read_only=ro)
    c.execute(f"set threads={threads};set memory_limit='{limit}';set temp_directory='{(P/'tmp').as_posix()}/{os.getpid()}';set preserve_insertion_order=false;set enable_progress_bar=false")
    return c
def rows(name):
    with Path(name).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def save(name,data):
    data=list(data)
    tmp=Path(str(name)+f'.{os.getpid()}.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=data[0].keys(),lineterminator='\n')
        w.writeheader();w.writerows(data)
    tmp.replace(name)
def js(name,data):
    tmp=Path(str(name)+f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str)+'\n',encoding='utf8')
    tmp.replace(name)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def ensure_space(n=135):
    if shutil.disk_usage(P).free<n*10**9:raise OSError('disk reserve reached')
def source(name):
    for root in [T/'private',A/'raw',P/'raw']:
        if (root/name).is_file():return root/name
    return P/'raw'/name
def inventory():
    return rows(T/'results/wiki_sources.csv')+[x for x in rows(T/'results/traffic_sources.csv') if x['source'].startswith('views-')]
def now():return datetime.now(timezone.utc).isoformat()
def valid(p,r):
    if not p.is_file() or p.stat().st_size!=int(r['bytes']):return False
    expected=r.get('official_sha256') or r.get('local_sha256')
    return not expected or expected==sha(p)
