"""Bounded, sequential and resumable archive acquisition. No remote SQL or code."""
from base import *
import requests,time,re
def get_one(r,stop=None,*,staging=None):
    name=r['file']
    assert Path(name).name==name and r['url'].startswith('https://dumps.wikimedia.org/other/')
    dst=source(name) if staging is None else staging/name
    if valid(dst,r):
        if dst.parent==P/'raw':
            meta=P/'raw'/(name+'.meta')
            # valid() has just streamed and verified this exact file if a
            # digest was supplied. Unsigned sources still need a local hash.
            h=r.get('official_sha256') or r.get('local_sha256') or sha(dst)
            if meta.exists():
                assert h==json.loads(meta.read_bytes())['sha256']
            else:
                js(meta,dict(file=name,sha256=h,url=r['url'],utc=now()))
        return
    if dst.exists():raise ValueError('stale source '+name)
    ensure_space()
    part=dst.with_suffix(dst.suffix+'.incomplete')
    total=int(r['bytes'])
    pos=part.stat().st_size if part.exists() else 0
    while pos<total:
        if stop is not None and stop.is_set():return
        end=min(pos+64*1024**2,total)-1
        headers={'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)',
                 'Accept-Encoding':'identity','Range':f'bytes={pos}-{end}'}
        with requests.get(r['url'],headers=headers,stream=True,timeout=(18,100)) as response:
            if response.status_code==429:
                if stop is not None:stop.set()
                wait=response.headers.get('Retry-After','60')
                time.sleep(max(int(wait) if wait.isdigit() else 90,60))
            response.raise_for_status()
            if response.status_code!=206 or response.headers.get('Content-Range')!=f'bytes {pos}-{end}/{total}':
                raise ValueError('wrong range '+str(response.headers.get('Content-Range')))
            with part.open('ab') as out:
                for b in response.iter_content(512*1024):
                    if stop is not None and stop.is_set():return
                    if pos+len(b)>end+1:raise ValueError('oversized chunk')
                    out.write(b);pos+=len(b)
            if pos!=end+1:raise ValueError('short response')
    if not valid(part,r):raise ValueError('archive validation '+name)
    part.replace(dst)
    if staging is None:
        js(P/'raw'/(name+'.meta'),dict(file=name,sha256=sha(dst),url=r['url'],utc=now()))
    print(now(),name,total,flush=True)
def run(files):
    for r in files:
        for attempt in range(7):
            try:
                get_one(r)
                break
            except (requests.RequestException,ValueError) as e:
                last_error=e
                print(now(),r['file'],str(e)[:160],flush=True)
                time.sleep(min(120,5*2**attempt))
        else:raise RuntimeError(r['file']) from last_error
if __name__=='__main__':
    pool=inventory()
    plan=[r for r in pool if r.get('source','').startswith('views-')]
    plan.sort(key=lambda r:abs((date.fromisoformat(r['day'])-date(2025,2,20)).days))
    run([r for r in plan if not (P/'views'/(r['day'].replace('-','')+'.json')).exists()])
