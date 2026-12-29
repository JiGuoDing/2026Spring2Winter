"""Plan January retrieval by file + offset, never by workload or content."""
from base import P,R,D,sha,now,ensure_space
from tail_index import HOME,URL,HEADER,indexes
from tail_stage import save
import json,sys,csv,gzip,re,time,requests,hashlib
from collections import defaultdict

WORK=HOME/'recovery29'
PLAN=R/'jan_ranges3108.json'
PILOT=R/'jan_ranges_trial3108.json'
MB=1024**2
PINS={'tail_index3108.json':'c2102a68f92a8510d5a76f498316f104d50e558f1b6a7263fb6f2d9617271f7c',
      'tail_recovery3108.json':'2d5b80fa9769ee5b1cbefa446f17226a9ac565319922ebbb6df2db757b58fba2',
      'tail_title_events3108.json':'1348ffd77e11bd52086fe916e7250d5fdbd08b8ad6731a46fbea6ecef99e3070',
      'tail_snapshot_first3108.json':'9b33d13478e528ea0d4b7c918a98ec1d59a2144f798be43a72e0f6706ea0e66b'}

def read(p):return json.loads(p.read_bytes())
def encoded(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n').encode()
def digest(raw):return hashlib.sha256(raw).hexdigest()

def inventory():
    if not __debug__:raise RuntimeError('no optimized Python')
    for n,h in PINS.items():
        if sha(R/n)!=h:raise ValueError(n)
    prior=read(R/'tail_index3108.json')
    path=HOME/'january_offsets.csv.gz'
    assert sha(path)==prior['offsets_sha256']
    sources={x[5]:i for i,x in enumerate(indexes(),1)}
    specs={};pids=set()
    with gzip.open(path,'rt',encoding='utf8') as f:
        for x in csv.DictReader(f):
            n=sources[x['xml']]
            item=specs.setdefault(n,dict(xml=x['xml'],offsets={}))
            start=int(x['start']);end=int(x['end_inclusive']) if x['end_inclusive'] else None
            assert start>=0 and (end is None or start<=end)
            block=item['offsets'].setdefault(start,[start,end,[]])
            assert block[1]==end
            pid=int(x['page_id'])
            assert pid not in pids
            pids.add(pid);block[2].append(pid)
    assert len(specs)==68 and len(pids)==30997
    for spec in specs.values():
        seq=spec['blocks']=sorted(spec.pop('offsets').values())
        assert all(a[1] is not None and a[1]<b[0] for a,b in zip(seq,seq[1:]))
    assert sum(len(x['blocks']) for x in specs.values())==26196
    return dict(sorted(specs.items()))

class PolicyStop(Exception):pass

def retrieve(client,xml,start,end,limit=64*MB):
    if not re.fullmatch(r'enwiki-20250123-pages-articles-multistream\d+\.xml-p\d+p\d+\.bz2',xml):
        raise ValueError('unexpected archive')
    assert type(start) is int and start>=0 and (end is None or 0<=end-start<limit)
    t=time.monotonic()
    with client.get(URL+xml,headers=dict(HEADER,Range=f"bytes={start}-{end if end is not None else ''}"),
                    stream=True,timeout=(18,90)) as response:
        if response.status_code in (403,429):raise PolicyStop('server response '+str(response.status_code))
        response.raise_for_status()
        if response.status_code!=206:raise IOError('range unsupported')
        m=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',response.headers.get('Content-Range',''))
        if not m:raise IOError('missing range')
        a,b,length=map(int,m.groups())
        if a!=start or b!=(end if end is not None else length-1) or not a<=b<length or b-a>=limit:
            raise IOError('wrong range')
        raw=bytearray()
        for part in response.iter_content(256*1024):
            if len(raw)+len(part)>b-a+1:raise IOError('oversized reply')
            raw.extend(part)
        if len(raw)!=b-a+1:raise IOError('short reply')
        return bytes(raw),dict(bytes=len(raw),seconds=round(time.monotonic()-t,5),length=length,start=a,end=b)

def trial():
    if PILOT.exists():return read(PILOT)
    specs=inventory()
    folder=WORK/'trial';folder.mkdir(parents=True,exist_ok=True)
    result=[]
    # Fixed file numbers and offsets. Change the order to reduce connection warm-up bias.
    for n,order in [(10,['merged','individual']),(37,['individual','merged']),(61,['merged','individual'])]:
        spec=specs[n];blocks=spec['blocks'][:8];a,b=blocks[0][0],blocks[-1][1]
        outcomes={};pieces={}
        for style in order:
            requests_meta=[]
            with requests.Session() as client:
                for lo,hi in ([(a,b)] if style=='merged' else [x[:2] for x in blocks]):
                    for retry in range(4):
                        try:
                            data,meta=retrieve(client,spec['xml'],lo,hi)
                            break
                        except (OSError,requests.RequestException):
                            if retry==3:raise
                            time.sleep(3*(retry+1))
                    requests_meta.append(meta)
                    for s,e,ids in blocks:
                        if lo<=s<=e<=hi:
                            raw=data[s-lo:e-lo+1]
                            assert raw.startswith(b'BZh') and len(raw)==e-s+1
                            h=digest(raw)
                            assert pieces.setdefault(s,h)==h
                            save(folder/f'{n:02}_{s}.block',raw)
            outcomes[style]=dict(transfers=len(requests_meta),seconds=round(sum(x['seconds'] for x in requests_meta),5),
                                bytes=sum(x['bytes'] for x in requests_meta),requests=requests_meta)
            print(now(),n,style,outcomes[style]['bytes'],outcomes[style]['seconds'],flush=True)
        assert len(pieces)==8 and len({x['length'] for v in outcomes.values() for x in v['requests']})==1
        result.append(dict(source=n,blocks=pieces,**outcomes))
    save(PILOT,encoded(dict(windows=result,pins=PINS,utc=now(),equal_blocks=24)))
    return read(PILOT)

if __name__=='__main__':
    if sys.argv[1:]==['--trial']:trial()
    else:print(len(inventory()))
