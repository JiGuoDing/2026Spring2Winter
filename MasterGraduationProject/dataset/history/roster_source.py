"""Stream a pinned page table from a public dump mirror as data. Never execute source SQL."""
from base import *
import requests,time
url='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250201/'
file='enwiki-20250201-page.sql.gz'
pin='b45f0c8641c8b92513aa5b5882ea89d8a47d05e8'
total=2244059381
folder=P/'roster'
if '--january' in sys.argv:
    url=url.replace('20250201','20250123')
    file=file.replace('20250201','20250123')
    pin='3d207fa013ded5e079bf383a5f88d5c3055e5d5e'
    total=2248039471
    folder=P/'roster_jan23'
    R=R/'jan23'
    R.mkdir(exist_ok=True)
if '--december' in sys.argv:
    assert '--january' not in sys.argv
    url=url.replace('20250201','20241201')
    file=file.replace('20250201','20241201')
    pin='4ee887dbc7fa0bded6a393f9e32cd455cbeb8214'
    total=2243721716
    folder=P/'roster_dec01'
    R=R/'dec01'
    R.mkdir(exist_ok=True)
manifest_name=file.replace('page.sql.gz','sha1sums.txt')
folder.mkdir(exist_ok=True)
raw=folder/file
part=folder/(file+'.incomplete')
def run():
    ensure_space(200)
    if raw.exists():raise FileExistsError(raw)
    with requests.Session() as s:
        s.headers.update({'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Accept-Encoding':'identity'})
        manifest=s.get(url+manifest_name,timeout=40)
        manifest.raise_for_status()
        assert [x.split()[0] for x in manifest.text.splitlines() if x.endswith('  '+file)]==[pin]
        if not (folder/'sha1sums.txt').exists():(folder/'sha1sums.txt').write_bytes(manifest.content)
        pos=part.stat().st_size if part.exists() else 0
        while pos<total:
            for attempt in range(8):
                pos=part.stat().st_size if part.exists() else 0
                end=min(total,pos+32*1024**2)-1
                try:
                    with s.get(url+file,stream=True,timeout=(20,85),headers={'Range':f'bytes={pos}-{end}'}) as r:
                        if r.status_code==429:
                            delay=r.headers.get('Retry-After','90')
                            time.sleep(max(90,int(delay) if delay.isdigit() else 90))
                        r.raise_for_status()
                        assert r.status_code==206 and r.headers['Content-Range']==f'bytes {pos}-{end}/{total}'
                        with part.open('ab') as out:
                            for b in r.iter_content(512*1024):
                                assert pos+len(b)<=end+1
                                out.write(b);pos+=len(b)
                        if pos!=end+1:raise IOError('short read')
                        print(now(),pos,total,flush=True)
                        break
                except (requests.RequestException,IOError) as e:
                    print(now(),type(e).__name__,flush=True);time.sleep(min(120,10*(attempt+1)))
            else:raise RuntimeError(pos)
    h=hashlib.sha1();sh=hashlib.sha256()
    with part.open('rb') as f:
        for b in iter(lambda:f.read(4<<20),b''):h.update(b);sh.update(b)
    assert h.hexdigest()==pin and part.stat().st_size==total
    part.rename(raw)
    js(R/'roster_source.json',dict(url=url+file,manifest=url+manifest_name,
           bytes=total,sha1=pin,sha256=sh.hexdigest(),snapshot_time_certified=False,checked=now()))
if __name__=='__main__':run()
