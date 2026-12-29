"""Assemble a bounded validation slice from the first full range of the expansion schedule."""
from collections import Counter,defaultdict
import sqlite3,datetime as dt
assert digest(Path('control/pack_history.py'))==arg['codec']
from pack_history import codec
fixtures()
for k,h in arg['shard'].items():assert digest(ROOT.parent/k)==h
frame='childguard420/combined.parquet'
events='partitions/events/2025-01.parquet'
assert digest(Path(frame))==arg['frame'] and digest(Path(events))==arg['january']
left,right=57290653,57354113
c.execute(f"""create temp table pages as select page_id,title,rev,nbytes,body,evidence
 from '{frame}' where page_id between {left} and {right}""")
bounds=one("select count(*),count(distinct page_id),count(distinct rev) from pages")
assert len(set(bounds))==1 and bounds[0]>0
want={r:(i,b) for i,r,b in rows("select page_id,rev,nbytes from pages where body='text_checked'")}
sh=Path('shards/p325')
db=sqlite3.connect('file:shards/p325/index.sqlite?mode=ro&immutable=1',uri=True)
blocks=defaultdict(list)
for rev,i,b,stamp,h,status,block,offset in db.execute("select rev,page,bytes,ts,digest,status,block,offset from revision where ts<'2025-02-01'"):
    if rev not in want:continue
    assert (i,b)==want[rev] and status in ('ok','empty')
    blocks[block].append((rev,i,b,stamp,h,offset))
def insert(table,values):
    if not values:return
    cols=list(zip(*values))
    sql=','.join(['unnest(?)']*len(cols))
    c.execute('insert into '+table+' select '+sql,[list(x) for x in cols])
    values.clear()
c.execute("""create temp table sources(page_id bigint,rev bigint,stamp timestamp,source_digest varchar,ref_count int,parsed varchar);
create temp table tokens(page_id bigint,rev bigint,kind varchar,target varchar,begin_char int,end_char int)""")
sources=[];tokens=[];seen=set()
with (sh/'body.zst').open('rb') as f:
    for block,items in sorted(blocks.items()):
        pos,length,rawlen,hashval=db.execute("select addr,compressed,raw,sha256 from block where id=?",(block,)).fetchone()
        f.seek(pos);raw=codec(f.read(length),rawlen)
        assert hashlib.sha256(raw).hexdigest()==hashval
        for rev,i,b,stamp,h,offset in items:
            assert rev not in seen
            seen.add(rev)
            fragment=raw[offset:offset+b]
            assert len(fragment)==b and int(hashlib.sha1(fragment).hexdigest(),16)==int(h,36)
            text=fragment.decode()
            edges=scan(text)
            state='ok' if edges is not None else 'unclosed'
            num=None
            if edges is not None:
                num=sum(x[0]=='ref' for x in edges)
                if not num==refs(text)==recount(text):state='ref_disagreement';num=None
                tokens.extend((i,rev,*x) for x in edges)
            sources.append((i,rev,stamp,h,num,state))
            if len(tokens)>25000:insert('tokens',tokens)
insert('sources',sources);insert('tokens',tokens)
assert seen==set(want)
db.close()
c.execute(f"""create temp table edits as select p.page_id,v.rev,v.ts,v.parent
 from '{events}' v join pages p on p.page_id=v.page_id and p.title=v.title
 where v.entity='revision' and v.ns=0 and v.ts>=timestamp '2025-01-17' and v.ts<timestamp '2025-01-31'""")
assert one('select count(*)=count(distinct rev) from edits')[0]
c.execute("create temp table traffic(page_id bigint,day_utc date,ready timestamp,visits bigint)")
daily={}
for day,manifest in sorted(arg['daily'].items()):
    path='partitions/views/'+day+'.parquet'
    sha_day,=[s.split('  ',1)[0] for s in (ROOT.parent/manifest).read_text().splitlines() if s.endswith('  phase2_20261225/'+path)]
    assert digest(Path(path))==sha_day
    daily[day]=sha_day
    d=dt.datetime.strptime(day,'%Y%m%d').date()
    assert one(f"select min(day_utc),max(day_utc),min(ready),max(ready) from '{path}'")==(d,d,*([dt.datetime.combine(d+dt.timedelta(days=2),dt.time())]*2))
    c.execute(f"""insert into traffic select p.page_id,v.day_utc,v.ready,sum(v.visits)
      from '{path}' v join pages p on p.page_id=v.page_id and p.title=v.title
      where v.ready<=timestamp '2025-02-01' group by all""")
assert one("select count(distinct day_utc),count(*)-count(distinct (page_id,day_utc)),countif(visits is null or visits<0) from traffic")== (14,0,0)
obj=dict(snapshot='2025-02-01T00:00:00Z',page_bounds=[left,right],scope='candidate_ids_in_p325',
 body=counts('select body,count(*) from pages group by 1'),parse=counts('select parsed,count(*) from sources group by 1'),
 tokens=counts('select kind,count(*) from tokens group by 1'),daily=daily,tables={},draw_allowed=False)
out.mkdir()
files=[]
for table,order in [('pages','page_id'),('edits','page_id,rev'),('traffic','page_id,day_utc'),('sources','page_id'),('tokens','page_id,begin_char,kind')]:
    dst=out/(table+'.parquet')
    c.execute(f"copy (select * from {table} order by {order}) to '{dst}' (format parquet,compression zstd)")
    obj['tables'][table]=dict(rows=one('select count(*) from '+table)[0],sha256=digest(dst))
    files.append(dst)
publish(obj,'核对第325包区间内候选的期初原文、同名同号修订与两周访问。只供业务规则验证',files)
