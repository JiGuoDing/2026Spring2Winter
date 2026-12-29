"""Archived public log. Extract only page actions before opening, without actor or comment."""
from land import *
import gzip,time,requests,hashlib,re,collections,xml.etree.ElementTree as ET
base='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250201/'
name='enwiki-20250201-pages-logging27.xml.gz'
pin='4f51e29101a5f89418a7102a4ea876e9b9e4a95c'
total=307853543
folder=P/'moves27'
def get():
    folder.mkdir(exist_ok=True)
    dst=folder/name
    part=folder/(name+'.incomplete')
    ensure_space(210)
    s=requests.Session()
    s.headers.update({'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Accept-Encoding':'identity'})
    source=s.get(base+'enwiki-20250201-sha1sums.txt',timeout=35)
    source.raise_for_status()
    assert pin+'  '+name in source.text.splitlines()
    if not dst.exists():
        while not part.exists() or part.stat().st_size<total:
            for attempt in range(8):
                pos=part.stat().st_size if part.exists() else 0
                end=min(pos+32*2**20,total)-1
                try:
                    with s.get(base+name,headers={'Range':f'bytes={pos}-{end}'},timeout=(20,75),stream=True) as r:
                        if r.status_code==429:time.sleep(max(90,int(r.headers.get('Retry-After','90'))))
                        r.raise_for_status()
                        assert r.status_code==206 and r.headers.get('Content-Range')==f'bytes {pos}-{end}/{total}'
                        with part.open('ab') as f:
                            for b in r.iter_content(2**19):
                                assert pos+len(b)<=end+1
                                f.write(b);pos+=len(b)
                        assert pos==end+1
                        print(now(),pos,total,flush=True)
                        break
                except requests.RequestException:
                    if attempt==7:raise
                    time.sleep(15*(attempt+1))
        with part.open('rb') as f:assert hashlib.file_digest(f,'sha1').hexdigest()==pin
        part.rename(dst)
    with dst.open('rb') as f:assert dst.stat().st_size==total and hashlib.file_digest(f,'sha1').hexdigest()==pin
    return dst
def parse(src):
    path=folder/'log.jsonl.gz'
    if (R/'moves27.json').exists():return
    temp=folder/f'log.{os.getpid()}.part'
    count=collections.Counter()
    first=last=None;earliest=latest=None
    days=set();raw=0;back=0;unknown=0
    with gzip.open(src,'rb') as s,gzip.open(temp,'wt',encoding='utf8') as dest:
        block=[]
        for line in s:
            if line.startswith(b'  <logitem>'):block=[line];continue
            if not block:continue
            block.append(line)
            if not line.startswith(b'  </logitem>'):continue
            b=b''.join(block);block=[];raw+=1
            stamp=re.search(rb'<timestamp>(.+?)</timestamp>',b)
            if not stamp:unknown+=1;continue
            t=stamp.group(1).decode()
            if first is None:first=t
            if last and t<last:back+=1
            last=t
            if not '2024-12-01'<=t<'2025-02-01':continue
            days.add(t[:10])
            if not any(x in b for x in (b'<type>move</type>',b'<type>delete</type>',b'<type>merge</type>',b'<type>import</type>')):continue
            item=ET.fromstring(b)
            kind=item.findtext('type')
            if kind not in ('move','delete','merge','import'):continue
            act=item.findtext('action')
            title=item.findtext('logtitle')
            params=(item.findtext('params') or '').encode()
            target=None
            a=re.search(rb'"4::target";s:(\d+):"',params)
            if a:
                end=a.end()+int(a[1])
                if params[end:end+2]==b'";':target=params[a.end():end].decode()
            m=re.search(rb'"associated_rev_id";(?:i:|s:\d+:")(\d+)',params)
            n=re.search(rb'"5::noredir";(?:s:\d+:"|[ib]:)([01])',params)
            count[kind+'/'+str(act)]+=1
            if kind=='move' and not target:count['target_unknown']+=1
            row=dict(log_id=int(item.findtext('id')),at_utc=t[:19].replace('T',' '),kind=kind,op=act,
                src=title.replace(' ','_') if title else None,dst=target.replace(' ','_') if target else None,
                associated=int(m[1]) if m else None,no_redirect=int(n[1]) if n else None)
            dest.write(json.dumps(row,ensure_ascii=False)+'\n')
        assert not block and first<'2024-12-01' and last>='2025-02-01' and len(days)==62
    if path.exists():raise FileExistsError(path)
    temp.rename(path)
    obj=dict(url=base+name,source_sha1=pin,source_bytes=total,source_sha256=sha(src),raw_rows=raw,unknown=unknown,
        first=first,last=last,backwards=back,observed_days=len(days),counts=count,sha256=sha(path),
        selection=['2024-12-01','2025-02-01'],utc=now())
    js(R/'moves27.json',obj)
    print(obj,flush=True)
if __name__=='__main__':
    parse(get())
    if not (P/'logs/gpu04_move_source27.json').exists():
        send('gpu04','move_source27',{'log27/log.jsonl.gz':folder/'log.jsonl.gz','log27/meta.json':R/'moves27.json'})
