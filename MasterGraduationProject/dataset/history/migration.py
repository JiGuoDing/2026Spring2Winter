"""Build a local inventory or verify a sealed staging tree. Never writes over business files.
Does not upload, delete, install packages, change permissions or switch a running service.
"""
from base import *
import re
from collections import Counter
root=D.parents[1]
regions=['dataset','design/research/public_data_audit_20261224','exp_motivation/data','experiments','sim']
gpu=json.loads((D/'gpu05_sources.json').read_bytes())
def classify(p):
    rel=p.relative_to(root)
    parts=rel.parts
    if set(parts)&{'.git','.venv','__pycache__','.deps','node_modules','logs','tmp','.pytest_cache'}:return 'runtime'
    name=p.name.lower()
    if name.startswith('.env'):return 'excluded_environment'
    if re.search('passwd|credentials|password|id_rsa|id_ed25519|secret|cookies?',name) or p.suffix.lower() in ('.key','.pem','.pfx','.p12','.ppk'):
        return 'review'
    if re.search(r'(\.part\d*|\.partial|\.building|\.incomplete|\.tmp|\.wal|-journal|-wal|-shm|\.pyc|\.lock)$',name):return 'transient'
    if name in ('progress.json','health.json','migration_estimate.json'):return 'runtime'
    if name.startswith('clock_') or re.fullmatch('state_[0-9]+.csv',name):return 'runtime'
    if name.endswith('.duckdb') and p.parent==P/'db' and name!='finance.duckdb':return 'archived_catalog'
    if name.endswith(('.sqlite','.duckdb','.db')) and any(Path(str(p)+suffix).exists() for suffix in ('.wal','-journal','-wal','-shm')):return 'open_db'
    return 'payload'
def walk():
    for region in regions:
        top=root/region
        if not top.is_dir():raise FileNotFoundError(top)
        for folder,subdirs,files in os.walk(top,onerror=lambda e: (_ for _ in ()).throw(e)):
            base=Path(folder)
            for sub in list(subdirs):
                p=base/sub
                if p.is_symlink() or getattr(p,'is_junction',lambda:False)():
                    subdirs.remove(sub)
                    yield region,p,'review'
                elif sub in ('.git','.venv','__pycache__','.deps','node_modules','logs','tmp','.pytest_cache'):
                    subdirs.remove(sub)
            for name in files:
                p=base/name
                yield region,p,'review' if p.is_symlink() else classify(p)
def stat_record(path):
    st=path.stat()
    return st.st_size,st.st_mtime_ns
def verified_hash(p):
    before=stat_record(p)
    h=sha(p)
    if stat_record(p)!=before:raise RuntimeError('changed during hashing '+str(p))
    return before[0],h
def inventory_report():
    details={key:Counter() for key in regions}
    kinds=Counter()
    for region,path,kind in walk():
        if kind in ('review','excluded_environment'):
            kinds[kind]+=1
            continue
        try:n=path.stat().st_size
        except FileNotFoundError:continue
        kinds[kind]+=1
        if kind in ('payload','archived_catalog'):
            details[region]['files']+=1
            details[region]['bytes']+=n
    remote=sum(x['bytes'] for x in gpu['files'])
    d=dict(utc=now(),estimate_only=True,roots=details,categories=kinds,gpu05_bytes=remote,
        proposed_bytes=sum(x['bytes'] for x in details.values())+remote,
        source_free_bytes=shutil.disk_usage(P).free)
    js(R/'migration_estimate.json',d)
    print(d)
def seal():
    from health import status
    state=status()
    if state['problems'] or any(j['done']!=j['target'] for j in state['jobs'].values()) or state['backup_pids']:
        raise RuntimeError('Incomplete or active inputs; use estimate only')
    selected={};manifest=[]
    for region,p,k in walk():
        if k in ('open_db','review'):raise RuntimeError('manual review '+str(p))
        if k in ('payload','archived_catalog'):
            name=p.relative_to(root).as_posix()
            selected[name]=stat_record(p)
            n,digest=verified_hash(p)
            dst=('archive/catalogs/'+p.name if k=='archived_catalog' else name)
            manifest.append(dict(origin='windows',source=name,path=dst,bytes=n,sha256=digest))
    after={}
    for _,p,k in walk():
        if k in ('open_db','review'):raise RuntimeError('changed: '+str(p))
        if k in ('payload','archived_catalog'):after[p.relative_to(root).as_posix()]=stat_record(p)
    if selected!=after:raise RuntimeError('inventory changed')
    # This is the Windows -> gpu04 manifest only. Body stores are sealed on their owning hosts.
    if not (R/'shard_catalog.json').is_file():raise RuntimeError('missing two-host routing catalog')
    if len(set(x['path'].casefold() for x in manifest))!=len(manifest):raise ValueError('collision')
    name=root/('migration_'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    with name.open('x',encoding='utf8') as f:json.dump(manifest,f,ensure_ascii=False,indent=1)
    print(name,sha(name),len(manifest))
def verify(target,manifest,expected):
    if sha(manifest)!=expected:raise ValueError('wrong manifest')
    rows_in=json.loads(manifest.read_bytes())
    if not rows_in or len(set(x['path'] for x in rows_in))!=len(rows_in):raise ValueError('invalid manifest')
    target=target.resolve(strict=True)
    for r in rows_in:
        p=target/r['path']
        if not p.resolve(strict=True).is_relative_to(target) or p.is_symlink():raise ValueError(r['path'])
        if verified_hash(p)!=(r['bytes'],r['sha256']):raise ValueError(r['path'])
    print('PASS',len(rows_in),sum(r['bytes'] for r in rows_in))
if __name__=='__main__':
    if sys.argv[1:]==['seal']:seal()
    elif sys.argv[1:]==['estimate']:inventory_report()
    elif len(sys.argv)==5 and sys.argv[1]=='verify':verify(Path(sys.argv[2]),Path(sys.argv[3]),sys.argv[4])
    else:raise ValueError('estimate | seal | verify ROOT MANIFEST SHA256')
