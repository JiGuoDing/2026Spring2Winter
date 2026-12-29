"""Account for all input bytes and daily raw counts. No user identifiers in results."""
import bz2, collections, hashlib, json, os, re, sys
from inventory import RAW, HERE, listing

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def records(path):
    with path.open('rb') as f:
        decoder=bz2.BZ2Decompressor()
        tail=b''
        while chunk:=f.read(2**20):
            while chunk:
                if decoder.eof: decoder=bz2.BZ2Decompressor()
                lines=(tail+decoder.decompress(chunk)).split(b'\n')
                tail=lines.pop()
                yield from lines
                chunk=decoder.unused_data
        if not decoder.eof: raise ValueError('truncated '+path.name)
        if tail: yield tail

def views(path):
    totals=collections.Counter()
    by_hour=[0]*24
    pattern=re.compile(rb'([A-X])([0-9]+)')
    for row in records(path):
        totals['input_rows']+=1
        if not row.startswith(b'en.wikipedia '): continue
        totals['en_rows']+=1
        fields=row.rsplit(b' ',4)
        if len(fields)!=5 or b' ' not in fields[0] or not fields[-2].isdigit():
            totals['unparsed']+=1
            continue
        _,pid,client,count,hourly=fields
        if not pid.isdigit() or int(pid)<=0:
            totals['unresolved_id_rows']+=1
            totals['unresolved_id_views']+=int(count)
        totals['views']+=int(count)
        pairs=pattern.findall(hourly)
        if (not pairs or sum(len(n)+1 for _,n in pairs)!=len(hourly)
            or len(set(h for h,_ in pairs))!=len(pairs)
            or sum(int(n) for _,n in pairs)!=int(count)):
            totals['bad_hour_rows']+=1
            continue
        for h,n in pairs: by_hour[h[0]-65]+=int(n)
    return dict(counts=totals,hours=by_hour)

def events(path,month):
    days={}
    ids=set()
    counts=collections.Counter()
    prev=b''
    for row in records(path):
        counts['input_rows']+=1
        fields=row.split(b'\t',5)
        if len(fields)<6 or fields[0]!=b'enwiki':
            counts['unparsed']+=1
            continue
        stamp=fields[4][:19]
        if len(stamp)!=19 or not stamp.startswith(month):
            counts['outside_or_missing']+=1
            continue
        if stamp<prev: counts['backwards']+=1
        prev=stamp
        day=stamp[:10]
        if day==b'2025-02-21' and fields[2]==b'revision':
            key=row.split(b'\t',29)[28]
            if key.isdigit() and int(key)>0: ids.add(int(key))
        if day not in days: days[day]=[stamp,stamp,0,0,0,0,0]
        entry=days[day]
        if stamp<entry[0]: entry[0]=stamp
        if stamp>entry[1]: entry[1]=stamp
        entry[2]+=1
        entry[3]+=fields[2]==b'revision'
        entry[4]+=fields[2]==b'page'
        entry[5]|=1<<int(stamp[11:13])
        entry[6]+=row.count(b'\t')!=77
    result={d.decode():dict(first=x[0].decode(),last=x[1].decode(),rows=x[2],revision=x[3],
                             page=x[4],hours=x[5].bit_count(),unexpected_width=x[6]) for d,x in days.items()}
    if ids:
        from link import KEYS,join
        if KEYS.exists():join(ids)
    return dict(counts=counts,days=result)

def scan(name,force=False):
    path=RAW/name
    out=HERE/'evidence'/(name+'.json')
    out.parent.mkdir(exist_ok=True)
    view=name.startswith('pageviews')
    expected=dict((f,n) for f,n,_ in listing('views-2025-02' if view else 'event'))[name]
    assert path.stat().st_size==expected
    key=digest(path)
    if not force and out.exists() and json.loads(out.read_bytes())['sha256']==key:
        return
    if not view:
        with path.open('rb') as f: assert f.read(4194304)==(RAW/(name+'.sample')).read_bytes()
    info=views(path) if view else events(path,name.split('.')[2].encode())
    info.update(file=name,bytes=expected,sha256=key)
    tmp=out.with_suffix('.tmp')
    tmp.write_text(json.dumps(info,sort_keys=True,indent=2)+'\n',encoding='utf8')
    os.replace(tmp,out)
    print(name,info['counts'],flush=True)
if __name__=='__main__':
    for arg in sys.argv[1:]:
        if arg!='--force':
            scan(arg,'--force' in sys.argv)
