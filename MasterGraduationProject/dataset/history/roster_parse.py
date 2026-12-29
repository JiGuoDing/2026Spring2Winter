"""Parse only known values as data, never execute dump SQL."""
from roster_source import *
import re,zlib
prefix=b'INSERT INTO \x60page\x60 VALUES '
pat=re.compile(rb"\(([0-9]+),(-?[0-9]+),'((?:[^'\\]++|\\.)*)',([01]),[01],[0-9.eE+-]+,'[0-9]{14}',(?:NULL|'[0-9]{14}'),([0-9]+),([0-9]+),(NULL|'[A-Za-z0-9_.-]+'),(?:NULL|'[^']*')\)([,;])")
def lines():
    decoder=zlib.decompressobj(31);tail=b'';pos=0
    h=hashlib.sha1();s=hashlib.sha256();start=time.time()
    while pos<total:
        try:
            with (raw if raw.exists() else part).open('rb') as f:
                f.seek(pos);b=f.read(1024**2)
        except FileNotFoundError:b=b''
        if not b:
            if time.time()-start>3600:raise TimeoutError(pos)
            time.sleep(4);continue
        start=time.time();pos+=len(b);h.update(b);s.update(b)
        batch=(tail+decoder.decompress(b)).split(b'\n')
        tail=batch.pop()
        yield from batch
    tail+=decoder.flush()
    if tail:yield tail
    assert decoder.eof and not decoder.unused_data and h.hexdigest()==pin
    while not (R/'roster_source.json').exists():
        if time.time()-start>1800:raise TimeoutError('waiting for checksum')
        time.sleep(8)
    assert s.hexdigest()==json.loads((R/'roster_source.json').read_bytes())['sha256']
def parse():
    seen=bytearray(90000000)
    c=db(threads=1,limit='195MB')
    dest=folder/('stage_'+str(os.getpid()))
    dest.mkdir()
    assert not (R/'roster_verified.json').exists()
    tmp=dest/'buffer.tsv'
    written=main=redirects=chunk=0;finished=False
    w=tmp.open('wb')
    def flush():
        nonlocal w,chunk
        w.close()
        target=dest/f'pages_{chunk:03}.parquet'
        c.execute(f"""copy (select page_id,ns,case when ns=0 then title end as title,is_redirect,rev,nbytes,is_wikitext
           from read_csv('{tmp.as_posix()}',columns={{'page_id':'integer','ns':'integer','title':'varchar','is_redirect':'bool','rev':'bigint','nbytes':'bigint','is_wikitext':'bool'}},
           delim='\t',quote='',escape='',header=false,auto_detect=false,parallel=false,strict_mode=true))
           to '{target.as_posix()}' (format parquet,compression zstd,row_group_size 65536)""")
        chunk+=1
        print(now(),chunk,written,main,redirects,flush=True)
        js(folder/'progress.json',dict(utc=now(),directory=dest.name,files=chunk,rows=written,main=main,
             redirects=redirects,complete=False))
        w=tmp.open('wb')
    for l in lines():
        if not l.startswith(prefix):
            if l.startswith(b'INSERT'):raise ValueError('unexpected table')
            if l.startswith(b'-- Dump completed on '):finished=l.decode()
            continue
        pos=len(prefix)
        buf=bytearray()
        while pos<len(l):
            mat=pat.match(l,pos)
            if not mat:raise ValueError((written,pos,l[pos:pos+190]))
            pid,ns,t,rd,rev,nbytes,model,sep=mat.groups();pos=mat.end()
            assert (sep==b';')==(pos==len(l))
            i=int(pid);assert i>0 and not seen[i]
            seen[i]=1;written+=1
            if ns==b'0':
                main+=1;redirects+=rd==b'1'
                if b'\\' in t:
                    assert not re.search(rb'(?<!\\)\\[0bnrtZ]',t)
                    t=re.sub(rb"\\(['\"\\])",rb"\1",t)
                assert b'\t' not in t and b'\n' not in t and t
            else:t=b''
            buf.extend(b'\t'.join((pid,ns,t,rd,rev,nbytes,b'1' if model==b"'wikitext'" else b'0'))+b'\n')
        w.write(buf)
        if w.tell()>=32*1024**2:flush()
    if w.tell():flush()
    w.close()
    assert seen.count(1)==written and main>redirects>0 and finished
    count=c.execute(f"""select count(*),count(*) filter(ns=0),count(*) filter(ns=0 and is_redirect),
          count(*) filter(ns=0 and not is_redirect and is_wikitext and nbytes>0 and rev>0)
          from read_parquet('{dest.as_posix()}/*.parquet')""").fetchone()
    assert count[:3]==(written,main,redirects)
    files={f.name:sha(f) for f in sorted(dest.glob('*.parquet'))}
    assert len(files)==chunk
    info=dict(utc=now(),rows=written,main=main,redirects=redirects,main_nonredirect=main-redirects,
         nonempty_wikitext_nonredirect=count[3],dump_footer=finished,parts=files,source=pin,
         eligible_for_sampling=False,complete=True)
    js(dest/'roster_verified.json',info)
    js(folder/'verified_directory.json',dict(directory=dest.name))
    js(R/'roster_verified.json',info)
    print('source and output counts verified',count)
if __name__=='__main__':parse()
