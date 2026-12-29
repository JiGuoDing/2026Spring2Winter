"""Resume verified ranges. Private compressed inputs never enter the public report."""
from inventory import *

def download(source,name):
    total=dict((f,s) for f,s,_ in listing(source))[name]
    step=16*1024**2
    path=RAW/name
    if path.exists():
        assert path.stat().st_size==total
        return
    def part(a):
        p=RAW/(name+f'.part{a}')
        end=min(total,a+step)-1
        if not p.exists():
            data=get(ROOT+URLS[source]+name,(a,end,total))
            with p.open('xb') as fp: fp.write(data)
        assert p.stat().st_size==end-a+1
        return p
    with ThreadPoolExecutor(2) as pool:
        files=list(pool.map(part,range(0,total,step)))
    digest=hashlib.sha256()
    with path.with_suffix('.part').open('wb') as out:
        for p in files:
            data=p.read_bytes()
            digest.update(data)
            out.write(data)
    path.with_suffix('.part').replace(path)
    print(name,total,digest.hexdigest(),flush=True)

if __name__=='__main__':
    jobs=[('event','2026-11.enwiki.2025-02.tsv.bz2'),
          ('views-2025-02','pageviews-20250221-user.bz2')]
    jobs += [('event',f'2026-11.enwiki.{m}.tsv.bz2') for m in MONTHS if m!='2025-02']
    failures=[]
    for source,name in jobs:
        try:
            download(source,name)
        except Exception as e:
            failures.append(name)
            print(name, str(e)[:250],flush=True)
    if failures:
        raise SystemExit('Incomplete archives (resume after cooldown): '+', '.join(failures))
