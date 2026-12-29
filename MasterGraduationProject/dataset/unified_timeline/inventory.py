"""Read public directories and sample the archives without executing external code."""
import bz2, hashlib, json, re, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime, timezone
import requests

HERE = Path(__file__).resolve().parent
RAW = HERE/'private'
ROOT = 'https://dumps.wikimedia.org/other/'
EVENT = 'mediawiki_history/2026-11/enwiki/'
TEXT = 'mediawiki_content_history/enwiki/2026-12-01/xml/7z/'
MONTHS = ('2024-12','2025-01','2025-02','2025-03')
URLS = {'event': EVENT, 'text': TEXT, 'checksum': TEXT+'SHA256SUMS'}
for m in MONTHS:
    URLS['views-'+m] = f'pageview_complete/{m[:4]}/{m}/'
    URLS['hour-'+m] = f'pageviews/{m[:4]}/{m}/'

def sha(data):
    return hashlib.sha256(data).hexdigest()

def get(url, bounds=None):
    headers = {'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)',
               'Accept-Encoding':'identity'}
    if bounds:
        headers['Range'] = 'bytes=%d-%d'%bounds[:2]
    for n in range(4):
        try:
            with requests.get(url, headers=headers, stream=True, timeout=(12,55)) as r:
                if r.status_code==429 and n<3:
                    delay=r.headers.get('Retry-After','')
                    time.sleep(max(30, int(delay) if delay.isdigit() else 60))
                    continue
                r.raise_for_status()
                if bounds:
                    a,b,total = bounds
                    if r.headers.get('Content-Range') != f'bytes {a}-{b}/{total}' or r.status_code!=206:
                        raise ValueError((url,r.status_code,r.headers.get('Content-Range')))
                data = r.content
                if bounds and len(data)!=b-a+1:
                    raise ValueError('short range')
                return data
        except (requests.RequestException,ValueError):
            if n==3: raise
            time.sleep(2**n)

def index(name):
    path = RAW/name
    if path.exists():
        return
    url = ROOT+URLS[name]
    data = get(url)
    if name!='checksum' and b'Index of /other/' not in data:
        raise ValueError(url)
    path.write_bytes(data)
    (RAW/(name+'.meta')).write_text(json.dumps(dict(url=url,utc=datetime.now(timezone.utc).isoformat(),
                                                     sha256=sha(data))),encoding='utf8')

def listing(name):
    data=(RAW/name).read_bytes()
    meta=json.loads((RAW/(name+'.meta')).read_bytes())
    if meta['sha256']!=sha(data) or meta['url']!=ROOT+URLS[name]:
        raise ValueError(name)
    for file,date,size in re.findall(r'<a href="([^"/]+)">.*?</a>\s+(\d+-[A-Za-z]+-\d{4} \d\d:\d\d)\s+(\d+)',data.decode()):
        yield file,int(size),date

def peek(args):
    name,filename=args
    d={f:s for f,s,_ in listing(name)}
    path=RAW/(filename+'.sample')
    if not path.exists():
        path.write_bytes(get(ROOT+URLS[name]+filename,(0,4194303,d[filename])))
    chunk=bz2.BZ2Decompressor().decompress(path.read_bytes())
    rows=chunk.split(b'\n')[:-1]
    print(filename,len(rows),'complete lines in prefix',flush=True)

if __name__=='__main__':
    RAW.mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(index,URLS))
        for name in URLS:
            if name!='checksum': print(name,len(list(listing(name))),flush=True)
        jobs=[('event',f'2026-11.enwiki.{m}.tsv.bz2') for m in MONTHS]
        jobs += [('views-'+m,'pageviews-'+m.replace('-','')+'01-user.bz2') for m in MONTHS]
        list(pool.map(peek,jobs))
