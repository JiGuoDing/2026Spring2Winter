"""Stream the selected copy in memory, re-read it and compare to the production index."""
import gzip, hashlib, itertools, json, socket, sqlite3, time
from pack_history import BASE, ROOT, codec, digest

COLS='rev,page,ts,parent,bytes,status,digest,kind,target,fragment'
START='2024-12-01 00:00:00'
OPEN='2025-02-01 00:00:00'
END='2025-03-08 00:00:00'

def select_window(c):
    c.execute('create temp table chosen(rev integer primary key)')
    c.execute('insert into chosen select rev from src.revision where ts>=? and ts<?',(START,END))
    # This includes every tie, even when a failed read or a redirect is the last state.
    c.execute('''insert into chosen select rev from src.revision
                 join (select page,max(ts) ts from src.revision where ts<? group by page)
                 using(page,ts)''',(START,))
    n=c.execute('select count(*) from chosen').fetchone()[0]
    c.execute('''create temp table parents as select distinct r.parent rev
                 from chosen s join src.revision r on r.rev=s.rev where r.parent>0''')
    c.execute('''insert or ignore into chosen select r.rev from parents p join src.revision r
                 on r.rev=p.rev where r.ts<?''',(END,))
    return n

def opening_rows(c,table):
    assert table in ('revision','src.revision')
    return c.execute(f'''select page,rev,ts,parent,bytes,status,digest,kind from {table}
                  join (select page,max(ts) ts from {table} where ts<? group by page) using(page,ts)
                  order by page,rev''',(OPEN,))

def probe(ref):
    started=time.monotonic()
    job=ref['job']
    assert __debug__ and socket.gethostname().split('.')[0]==ref['host']
    path=ROOT/'shards'/job
    receipt=ROOT/ref['receipt']
    assert digest(receipt)==ref['proof_sha256']
    entries=[s.split('  ',1) for s in receipt.read_text().splitlines()]
    assert len(entries)==4 and {BASE/k for h,k in entries}=={path/k for k in ('index.sqlite','body.zst','opening.tsv.gz','stats.json')}
    assert all(digest(BASE/k)==h for h,k in entries)
    assert digest(ROOT/'inputs'/ref['file'])==ref['sha256']
    c=sqlite3.connect(':memory:',uri=True)
    c.execute('pragma temp_store=memory')
    c.execute('attach database ? as src',((path/'index.sqlite').as_uri()+'?mode=ro&immutable=1',))
    c.execute('pragma src.cache_size=-60000')
    assert c.execute('pragma src.quick_check').fetchone()==('ok',)
    count=c.execute('select count(*) from src.revision').fetchone()[0]
    assert count==ref['counts']['total']-ref['counts']['future']
    base=select_window(c)
    c.execute('''create table revision(rev integer primary key,page integer,ts text,parent integer,bytes integer,
              status text,digest text,kind text,target text,fragment text,block integer,offset integer)''')
    c.execute('create table block(id integer primary key,addr integer,compressed integer,raw integer,sha256 text)')
    buf=bytearray()
    frames=[]
    addr=0
    def flush():
        nonlocal addr
        raw=bytes(buf)
        packed=codec(raw)
        c.execute('insert into block values(?,?,?,?,?)',(len(frames),addr,len(packed),len(raw),hashlib.sha256(raw).hexdigest()))
        frames.append(packed)
        addr+=len(packed)
        buf.clear()
    last=None
    valid_bytes=unavailable=active=0
    query='select '+COLS+',block,offset from src.revision join chosen using(rev) order by block,offset,rev'
    with (path/'body.zst').open('rb') as f:
        for row in c.execute(query):
            block,pos=row[-2:]
            target=(None,None)
            if row[5] in ('ok','empty'):
                if last!=block:
                    start,n,size,h=c.execute('select addr,compressed,raw,sha256 from src.block where id=?',(block,)).fetchone()
                    f.seek(start)
                    data=codec(f.read(n),size)
                    assert hashlib.sha256(data).hexdigest()==h
                    last=block
                body=data[pos:pos+row[4]]
                assert len(body)==row[4] and int(hashlib.sha1(body).hexdigest(),16)==int(row[6],36)
                if len(buf)>=4<<20:flush()
                target=(len(frames),len(buf))
                buf.extend(body)
                valid_bytes+=len(body)
            else:
                assert row[5] in ('missing','inconsistent') and (block,pos)==(None,None)
                unavailable+=1
            c.execute('insert into revision values(?,?,?,?,?,?,?,?,?,?,?,?)',row[:-2]+target)
            active+=1
    if active>unavailable:flush()
    c.execute('create index page_time on revision(page,ts)')
    c.commit()
    assert c.execute('pragma main.quick_check').fetchone()==('ok',)
    assert active==c.execute('select count(*) from chosen').fetchone()[0]
    # Compare every original interval change and every immediately preceding state independently.
    assert not c.execute('''select rev from src.revision r where ts<? and (ts>=? or not exists
      (select 1 from src.revision s where s.page=r.page and s.ts>r.ts and s.ts<?))
       except select rev from revision''',(END,START,START)).fetchone()
    import operator
    a=c.execute('select '+COLS+' from src.revision join chosen using(rev) order by rev')
    b=c.execute('select '+COLS+' from revision order by rev')
    assert all(operator.eq(i,j) for i,j in itertools.zip_longest(a,b))
    prev=None
    confirmed=0
    for bid,pos,n,h in c.execute('select block,offset,bytes,digest from revision where block is not null order by block,offset'):
        if bid!=prev:
            at,length,size,signature=c.execute('select addr,compressed,raw,sha256 from block where id=?',(bid,)).fetchone()
            assert len(frames[bid])==length
            raw=codec(frames[bid],size)
            assert hashlib.sha256(raw).hexdigest()==signature
            prev=bid
        assert pos>=0 and pos+n<=len(raw) and int(hashlib.sha1(raw[pos:pos+n]).hexdigest(),16)==int(h,36)
        confirmed+=1
    assert confirmed==active-unavailable
    ties=opening=0
    pid=None
    with gzip.open(path/'opening.tsv.gz','rt') as f:
        for a,b,line in itertools.zip_longest(opening_rows(c,'src.revision'),opening_rows(c,'revision'),f):
            assert a==b and line=='\t'.join('' if t is None else str(t) for t in b)+'\n'
            opening+=1
            ties+=pid==a[0]
            pid=a[0]
    assert opening==ref['counts']['opening_rows']
    dbsize=c.execute('pragma main.page_count').fetchone()[0]*c.execute('pragma main.page_size').fetchone()[0]
    c.close()
    return dict(job=job,host=ref['host'],source_sha256=ref['sha256'],receipt_sha256=ref['proof_sha256'],
       archive=ref['bytes'],decoded=ref['shard_bytes'],indexed_rows=count,active=active,base_rows=base,
       parent_extra=active-base,opening=opening,ties=ties,unavailable=unavailable,visible_bytes=valid_bytes,
       index_bytes=dbsize,frame_bytes=addr,sidecar_bytes=sum((path/k).stat().st_size for k in ('stats.json','opening.tsv.gz')),
       seconds=round(time.monotonic()-started,3))
