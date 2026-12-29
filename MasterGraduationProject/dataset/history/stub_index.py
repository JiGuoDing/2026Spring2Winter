"""Pin candidate IDs first. Project public article metadata without taking any user fields."""
from land import *
from stub_fetch import folder,index
import gzip,re,xml.etree.ElementTree as ET,time
def read(path):return json.loads(path.read_bytes())
def targets():
    fp=folder/'ids.txt'
    if not fp.exists():
        refs={k:read(R/(label+'.json'))['report'][key] for k,label,key in [
            ('strata108/strata','strata108','sha256'),('ownership108/review_needed','ownership108','sha256'),
            ('aligned108/review','aligned108','review_hash')]}
        code="""import sys,hashlib
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
for f,h in %r.items():assert digest(Path(f+'.parquet'))==h
c=duckdb.connect(config={'threads':2,'memory_limit':'3GB'})
for row in c.execute(\"\"\"select page_id from 'strata108/strata.parquet' where recency='unknown'
 union select event_owner from 'ownership108/review_needed.parquet'
 union select page_id from 'aligned108/review.parquet'
 order by 1\"\"\").fetchall():print(row[0])
"""%refs
        for i in range(5):
            try:
                data=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout
                break
            except subprocess.CalledProcessError:
                if i==4:raise
                time.sleep(10)
        assert all(x.isdigit() for x in data.splitlines()) and 197089<=len(data.splitlines())<=202256
        with fp.open('xb') as f:f.write(data)
    wanted={int(x) for x in fp.read_bytes().splitlines()}
    return wanted,sha(fp)
def parse(src,out,wanted):
    from collections import Counter
    stats=Counter()
    with gzip.open(src,'rb') as stream,gzip.open(out,'wt',encoding='utf8') as writer:
        tail=b''
        while data:=stream.read(4*1024**2):
            pages=(tail+data).split(b'</page>')
            tail=pages.pop()
            assert len(tail)<16*2**20
            for b in pages:
                pos=b.find(b'<page>')
                assert pos>=0
                stats['pages']+=1
                idx=b.find(b'<id>',pos)
                assert idx>0
                pid=int(b[idx+4:b.index(b'</id>',idx)])
                if pid not in wanted:continue
                node=ET.fromstring(b[pos:]+b'</page>')
                assert int(node.findtext('id'))==pid
                rev,=node.findall('revision')
                txt=rev.find('text')
                if txt is None:txt=rev.find('.//text')
                stamp=rev.findtext('timestamp')
                if not stamp or stamp>='2025-02-01':stats['excluded']+=1;continue
                h=rev.findtext('sha1') or (txt.get('sha1') if txt is not None else None)
                length=txt.get('bytes') if txt is not None else None
                rec=dict(page_id=pid,ns=int(node.findtext('ns')),title=node.findtext('title').replace(' ','_'),
                    redirect=node.find('redirect') is not None,rev=int(rev.findtext('id')),
                    parent=int(rev.findtext('parentid') or 0),ts=stamp[:19].replace('T',' '),
                    nbytes=int(length) if length else None,digest=h,model=rev.findtext('model'))
                writer.write(json.dumps(rec,ensure_ascii=False)+'\n')
                stats['selected']+=1
        assert b'<page>' not in tail and stats['pages']>0
    return dict(stats)
def main():
    wanted,h=targets()
    done={}
    print(now(),'targets',len(wanted),flush=True)
    for i,(name,meta) in enumerate(read(index)['files'].items(),1):
        for _ in range(1080):
            if (R/'jan_stubs_ready.json').exists():
                receipt=read(R/'jan_stubs_ready.json')
                if name in receipt['hashes']:break
            time.sleep(10)
        else:raise TimeoutError(name)
        src=folder/name
        assert sha(index)==receipt['pins'] and sha(src)==receipt['hashes'][name]
        out=folder/f'subset{i:02}.jsonl.gz'
        stamp=folder/f'subset{i:02}.json'
        if not stamp.exists():
            assert not out.exists()
            tmp=folder/f'{i}.{os.getpid()}.tmp'
            count=parse(src,tmp,wanted)
            tmp.rename(out)
            js(stamp,dict(counts=count,sha256=sha(out),targets=h,source=sha(src)))
        row=read(stamp)
        assert row['targets']==h and row['sha256']==sha(out) and row['source']==receipt['hashes'][name]
        done[out.name]=row
        js(R/'jan_stubs_progress.json',dict(utc=now(),pins=sha(index),ids=len(wanted),targets=h,parsed=len(done),
           selected=sum(x['counts'].get('selected',0) for x in done.values()),parts=done))
        print(now(),name,row['counts'],flush=True)
    assert len(done)==27
    dest=R/'jan_stubs_projection.json'
    if not dest.exists():js(dest,read(R/'jan_stubs_progress.json'))
    if not (P/'logs/gpu04_jan_stubs_projection.json').exists():
        upload={'stub23/'+f:folder/f for f in done}
        upload.update({'stub23/files.json':index,'stub23/info.json':dest,'stub23/ids.txt':folder/'ids.txt'})
        send('gpu04','jan_stubs_projection',upload)
if __name__=='__main__':main()
