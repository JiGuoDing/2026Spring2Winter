"""Audit the 52 dated revision conflicts using independent January text blocks.

Keep target rows in memory. Stage verified blocks locally, sign the evidence on
gpu04 and make no changes to page selection or the version used for sampling.
"""
from land import *
from concurrent.futures import ThreadPoolExecutor,as_completed
import bz2,re,time,requests,xml.etree.ElementTree as ET

URL='https://wikimedia.bytemark.co.uk/wikimedia.org/dumps/enwiki/20250123/'
STAGE=P/'janblocks612'
HASHES=P/'roster_jan23/sha1sums.txt'
HEADER={'User-Agent':'PublicDataThesisAudit/1.0 (academic historical data inventory)','Accept-Encoding':'identity'}

def targets():
    info=json.loads((R/'ownertrace612.json').read_bytes())['report']
    assert info['rows']==52 and not info['eligibility_changed']
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
checks=%r
for p,h in checks.items():assert digest(Path(p))==h
c=duckdb.connect(config={'threads':2,'memory_limit':'4GB'})
parts=sorted(p for p in checks if p.startswith('stubmain/'))
q=c.execute(f'''select a.page_id,a.rev,strftime(a.ts,'%%Y-%%m-%%dT%%H:%%M:%%SZ'),b.nbytes,b.title,coalesce(s.parent,0),
    case when a.xml_match then x.digest end
    from 'ownertrace612/evidence.parquet' a join 'childguard588/combined.parquet' b using(page_id,rev)
    join read_parquet({parts!r}) s using(page_id,rev)
    left join 'population/xml612_months18.parquet' x on x.rev=a.rev and x.page_id=a.event_id
    where a.january_exact and a.stub_match and a.december_exact order by 1''').fetchall()
print(json.dumps(q))"""%dict({'ownertrace612/evidence.parquet':info['tables']['evidence'],
      'childguard588/combined.parquet':info['inputs']['frame588'],
      'population/xml612_months18.parquet':info['inputs']['current']},
      **{f'stubmain/part{int(k):02}.parquet':v['sha256'] for k,v in info['inputs']['files'].items()})
    data=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
                       input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert len(data)==len(set(v[0] for v in data))==52 and sum(v[-1] is not None for v in data)==46
    return {v[0]:v for v in data}

def index_offsets(data,wanted):
    found={}
    current=None
    active=[]
    for row in bz2.decompress(data).splitlines():
        addr,key,title=row.split(b':',2)
        pos,pid=int(addr),int(key)
        if current!=pos:
            assert current is None or pos>current
            for old in active:found[old][1]=pos-1
            active=[]
            current=pos
        if pid in wanted:
            assert pid not in found
            found[pid]=[pos,None,title.decode().replace(' ','_')]
            active.append(pid)
    return found

def verify_block(raw,item,header):
    pid,rev,ts,size,title,parent,expected=item
    parser=bz2.BZ2Decompressor()
    xml=parser.decompress(raw,max_length=64*1024**2)
    assert parser.eof and not parser.unused_data
    # The first/last blocks can include the outer document prologue/epilogue.
    pages=re.findall(rb'<page(?:\s[^>]*)?>.*?</page>',xml,re.S)
    matches=[p for p in map(ET.fromstring,pages) if p.findtext('id')==str(pid)]
    assert len(matches)==1
    p=matches[0]
    r,=p.findall('revision')
    body=r.find('text')
    assert body is not None and 'deleted' not in body.attrib and body.text is not None
    content=body.text.encode()
    code=r.findtext('sha1')
    assert int.from_bytes(hashlib.sha1(content).digest(),'big')==int(code,36)
    assert p.findtext('title').replace(' ','_')==header==title.replace(' ','_') and p.findtext('ns')=='0'
    assert p.find('redirect') is None and r.findtext('model')=='wikitext'
    assert int(r.findtext('id'))==rev and int(r.findtext('parentid') or 0)==parent
    assert r.findtext('timestamp')==ts and ts<'2025-02-01' and len(content)==size==int(body.attrib['bytes'])
    assert expected is None or int(code,36)==int(expected,36)
    return dict(page_id=pid,revision=rev,parent=parent,ts=ts,sha1=code,body_bytes=size,
        raw_sha256=hashlib.sha256(content).hexdigest(),other_xml_verified=expected is not None)

def obtain(client,path,url,check,start=None,end=None):
    if path.exists():return check(path.read_bytes())
    headers=dict(HEADER)
    if start is not None:headers.update(Range=f"bytes={start}-{end if end is not None else ''}")
    for attempt in range(3):
        try:
            with client.get(url,headers=headers,timeout=(12,50),stream=True) as r:
                r.raise_for_status()
                if start is not None:
                    assert r.status_code==206
                    a,b,total=map(int,re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',r.headers['Content-Range']).groups())
                    assert a==start and b==(end if end is not None else total-1) and a<=b<total and b-a<16*1024**2
                else:assert r.status_code==200
                data=r.content
                if start is not None:assert len(data)==b-a+1
            result=check(data)
            with path.open('xb') as out:out.write(data)
            return result
        except requests.RequestException:
            if attempt==2:raise
            time.sleep(4+attempt*6)

def process(job):
    idx,xml,expected,group=job
    def check(data):
        assert hashlib.sha1(data).hexdigest()==expected
        return index_offsets(data,group)
    with requests.Session() as client:
        hits=obtain(client,STAGE/idx,URL+idx,check)
        assert set(hits)==set(group)
        result=[]
        for pid,(a,b,title) in sorted(hits.items()):
            name=xml+'.'+str(a)+'.block'
            details=obtain(client,STAGE/name,URL+xml,lambda data:verify_block(data,group[pid],title),a,b)
            details.update(index=idx,index_sha1=expected,xml=xml,block=name,
                           block_sha256=sha(STAGE/name),byte_range=[a,a+(STAGE/name).stat().st_size-1])
            result.append(details)
        return result

def main():
    STAGE.mkdir(exist_ok=True)
    data=targets()
    hashes={row.split()[1]:row.split()[0] for row in HASHES.read_text().splitlines() if len(row.split())==2}
    jobs=[]
    for name,expected in hashes.items():
        m=re.fullmatch(r'enwiki-20250123-pages-articles-multistream-index(\d+)\.txt-p(\d+)p(\d+)\.bz2',name)
        if not m:continue
        i,lo,hi=map(int,m.groups())
        group={pid:v for pid,v in data.items() if lo<=pid<=hi}
        xml=name.replace(f'-index{i}.txt',f'{i}.xml')
        assert xml in hashes
        if group:jobs.append((name,xml,expected,group))
    assert sorted(k for job in jobs for k in job[3])==sorted(data)
    print(now(),'planned',len(jobs),'indexes',len(data),'targets',flush=True)
    rows_out=[]
    failed=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks={pool.submit(process,job):job[0] for job in jobs}
        for task in as_completed(tasks):
            try:rows_out.extend(task.result())
            except Exception as e:
                print(now(),tasks[task],str(e)[:150],type(e).__name__,flush=True)
                failed.append(tasks[task])
            print(now(),'verified',len(rows_out),'failed groups',len(failed),flush=True)
    if failed:raise RuntimeError(failed)
    assert len(rows_out)==52
    proof=dict(base=URL,checksums=sha(HASHES),targets=sha(R/'ownertrace612.json'),script=sha(Path(__file__)),
        index_files=len(jobs),verified=len(rows_out),other_xml_verified=sum(r['other_xml_verified'] for r in rows_out),
        whole_xml_verified=False,full_history=False,eligibility_changed=False,draw_allowed=False,sample_drawn=False)
    report=STAGE/'manifest.json'
    detail=dict(proof,entries=sorted(rows_out,key=lambda x:x['page_id']))
    if not report.exists():js(report,detail)
    assert json.loads(report.read_bytes())==detail
    files={'janblocks612/'+name:STAGE/name for name in {'manifest.json'}|{r[k] for r in rows_out for k in ('block','index')}}
    rec=P/'logs/gpu04_janblocks612.json'
    if not rec.exists():send('gpu04','janblocks612',files)
    ack=json.loads(rec.read_bytes())
    assert ack['hashes']=={'phase2_20261225/'+k:sha(f) for k,f in files.items()}
    proof.update(manifest=ack['manifest'],details=sha(report),transfer_bytes=ack['bytes'])
    dest=R/'janblocks612.json'
    if not dest.exists():js(dest,proof)
    assert json.loads(dest.read_bytes())==proof
    print(now(),'signed',proof,flush=True)
if __name__=='__main__':main()
