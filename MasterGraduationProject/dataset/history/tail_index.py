"""Verify snapshot block indexes. A byte range is a locator, not a body or page eligibility."""
import bz2,csv,gzip,hashlib,io,json,re,sys,time
from collections import Counter,defaultdict
from base import P,D,R,sha,ensure_space,js,now
from tail_stage import save
from trace_january_blocks import URL,HEADER,HASHES,STAGE
import requests

HOME=P/'tail3108'
CACHE=HOME/'snapshot_indices'
TARGETS=HOME/'january_targets.csv.gz'
OUTPUT=R/'tail_index3108.json'
PIN='9f916e45b41f6be55c71254297f9f2675beca7f2ba6bd36219484aa1efbe1ca6'

def indexes():
    assert __debug__ and sha(HASHES)==PIN and URL=='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250123/'
    files={line.split()[1]:line.split()[0] for line in HASHES.read_text().splitlines() if len(line.split())==2}
    all_idx=[]
    for name,h in files.items():
        m=re.fullmatch(r'enwiki-20250123-pages-articles-multistream-index(\d+)\.txt-p(\d+)p(\d+)\.bz2',name)
        if not m:continue
        number,lo,hi=map(int,m.groups())
        xml=name.replace(f'-index{number}.txt',f'{number}.xml')
        assert xml in files and lo<=hi and re.fullmatch('[0-9a-f]{40}',h)
        all_idx.append((lo,hi,number,name,h,xml))
    all_idx.sort()
    assert len(all_idx)==68 and all(a[1]<b[0] for a,b in zip(all_idx,all_idx[1:]))
    return all_idx

def index_path(name):
    for folder in [STAGE,P/'historical_exception',CACHE]:
        if (folder/name).exists():return folder/name
    return CACHE/name

def verify(path,h):
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha1').hexdigest()!=h:raise ValueError('bad index '+path.name)

def fetch(seq):
    CACHE.mkdir(exist_ok=True)
    with requests.Session() as client:
        for i,(_,_,_,name,h,_) in enumerate(seq,1):
            dest=index_path(name)
            if not dest.exists():
                ensure_space(230)
                for a in range(4):
                    try:
                        with client.get(URL+name,headers=HEADER,timeout=(15,65)) as response:
                            if response.status_code in (403,429):raise RuntimeError('server policy '+str(response.status_code))
                            response.raise_for_status()
                            raw=response.content
                        assert hashlib.sha1(raw).hexdigest()==h
                        save(dest,raw)
                        time.sleep(1)
                        break
                    except requests.RequestException:
                        if a==3:raise
                        time.sleep(6*(a+1))
            verify(dest,h)
            print(now(),i,'index',name,flush=True)

def locate(path,group):
    found={};active=[];last=-1
    with bz2.open(path,'rb') as f:
        for line in f:
            b,k,title=line.rstrip(b'\n').split(b':',2)
            offset,pid=int(b),int(k)
            if offset!=last:
                assert offset>last
                for member in active:found[member][1]=offset-1
                active=[]
                last=offset
            if pid in group:
                assert pid not in found
                found[pid]=[offset,None,title.decode('utf8').replace(' ','_')]
                active.append(pid)
    return found

def match(seq):
    assert sha(HASHES)==PIN
    proof=json.loads((R/'tail_recovery3108.json').read_bytes())
    assert proof['files']['private/tail3108/january_targets.csv.gz']==sha(TARGETS)
    with gzip.open(TARGETS,'rt',encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
    targets={int(r['page_id']):r for r in rows}
    assert len(targets)==len(rows)==30997
    locators=[];blocks={};prior={};sizes=Counter();part_diff=0;names=Counter()
    for lo,hi,num,name,h,xml in seq:
        path=index_path(name)
        verify(path,h)
        prior[name]=dict(path=path.relative_to(D).as_posix(),sha1=h,sha256=sha(path))
        group={p for p in targets if lo<=p<=hi}
        if not group:continue
        hits=locate(path,group)
        assert set(hits)==group
        for p,(start,end,title) in hits.items():
            row=targets[p]
            part_diff+=int(row['jan_part'])!=num
            reason='unknown' if not row.get('title') else ('matched' if row['title'].replace(' ','_')==title else 'different')
            names[reason]+=1
            locators.append([p,int(row['rev']),name,xml,start,end,title,reason])
            assert blocks.setdefault((xml,start),end)==end
            sizes[xml]+=1
        print(now(),'located',len(locators),len(blocks),flush=True)
    assert len(locators)==len(targets)
    out=io.StringIO(newline='')
    writer=csv.writer(out,lineterminator='\n')
    writer.writerow(['page_id','rev','index','xml','start','end_inclusive','title','title_status'])
    writer.writerows(sorted(locators))
    dest=HOME/'january_offsets.csv.gz'
    save(dest,gzip.compress(out.getvalue().encode(),mtime=0))
    info=dict(checkpoint=3108,targets_sha256=sha(TARGETS),indices=prior,sha1sums=PIN,
        index_count=len(seq),target_count=len(targets),block_count=len(blocks),sources=dict(sizes),part_diff=part_diff,
        unknown_size_last_blocks=sum(v is None for v in blocks.values()),title_status=names,
        known_bytes=sum(v-a+1 for (_,a),v in blocks.items() if v is not None),offsets_sha256=sha(dest),
        script=sha(D/'tail_index.py'),retrieved_bodies=False,integrated=False,draw_allowed=False)
    save(OUTPUT,json.dumps(info,ensure_ascii=False,indent=2,sort_keys=True).encode())

if __name__=='__main__':
    import msvcrt
    with (HOME/'index.lock').open('a+b') as g:
        g.seek(0);msvcrt.locking(g.fileno(),msvcrt.LK_NBLCK,1)
        seq=indexes()
        if sys.argv[1:]==['--fetch']:
            fetch(seq)
            print(now(),'verified all index files')
        elif sys.argv[1:]==['--match']:match(seq)
        else:print(len(seq),sum(index_path(r[3]).exists() for r in seq))
