"""Read-only gpu04 probe for the fixed 1332 -> 1356 checkpoint. No disk output."""
import gzip,hashlib,json,os,socket,sys,time,zlib
from pathlib import Path
if not __debug__:raise RuntimeError('assertions required')
assert socket.gethostname().split('.')[0]=='gpu04'
assert Path.cwd()==Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')
assert os.nice(0)>=15
sys.path.insert(0,'runtime/python313')
import duckdb
assert duckdb.__version__=='1.4.3'
started=time.monotonic()
def elapsed():return round(time.monotonic()-started,3)
def digest(b):return hashlib.sha256(b).hexdigest()
def pinned(p,h):
    assert p.resolve()==Path.cwd()/p
    with p.open('rb') as src:assert hashlib.file_digest(src,'sha256').hexdigest()==h
def exact(b,h):
    if digest(b)!=h:raise ValueError('corrupt stream')
def receive(n,h):
    b=sys.stdin.buffer.read(n)
    assert len(b)==n
    exact(b,h)
    return b
def require_zero(row):
    if any(v!=0 for v in row):raise ValueError('mismatch '+str(row))
spec=json.loads(sys.stdin.buffer.readline())
assert len(spec['inputs'])==24
db=duckdb.connect(config={'threads':2,'memory_limit':'9GB','temp_directory':'',
                          'preserve_insertion_order':False})
db.execute('set enable_progress_bar=false')
def one(sql):return db.execute(sql).fetchone()
assert one("select current_setting('temp_directory')")==('',)
db.execute("""create temp table raw(pid bigint,rev bigint,ts timestamp,parent bigint,
 nbytes bigint,quality varchar,digest varchar,kind varchar,job int)""")
for j,entry in enumerate(spec['inputs'],1333):
    job,lo,hi,count,size,h=entry
    assert job=='p'+str(j)
    block=gzip.decompress(receive(size,h)).decode('ascii').removesuffix('\n')
    lines=block.split('\n')
    assert len(lines)==count and all(line.count('\t')==7 for line in lines)
    db.execute("""insert into raw
       select a[1],a[2],a[3],a[4],a[5],a[6],nullif(a[7],''),a[8],?
       from (select string_split(unnest(string_split(?, '\n')),'\t') a)""",[j,block])
    assert one(f'select count(*),countif(pid not between {lo} and {hi}) from raw where job={j}')==(count,0)
ties=zlib.decompress(receive(*spec['ties']))
exact(ties,spec['ties_raw'])
items=json.loads(ties)
assert len(items)==spec['ties_count']
assert sys.stdin.buffer.read(1)==b''
db.execute("""create temp table tied as select unnest(?) pid,unnest(?) rev""",
           [[int(r[1]) for r in items],[int(r[2]) for r in items]])
ingested=elapsed()
for src,key in [('xml1332_months18','base'),('prefix_018','anchor')]:
    p=Path(f'population/{src}.parquet')
    pinned(p,spec[key])
    db.execute(f"create view {key} as from '{p}'")
total=spec['rows']
assert one("""select count(*),count(distinct rev),countif(ts is null or ts>='2025-02-01'),
             countif(pid is null or rev<=0) from raw""")== (total,total,0,0)
require_zero(one("""select count(*) from (select pid from raw group by pid having min(ts)<>max(ts))"""))
assert one("select count(*),sum(ties) from base")==tuple(spec['prior_counts'])
require_zero(one("""select count(*) from (select page_id,rev,ties from base where ties>1) b
 full join (select pid,count(*) n,min(rev) head from tied group by pid) t on b.page_id=t.pid
 where (b.rev,b.ties) is distinct from (t.head,t.n)"""))
assert one('select count(distinct rev) from tied')==(len(items),)
require_zero(one("select count(*) from base b semi join raw r on b.page_id=r.pid"))
require_zero(one("select count(*) from base b semi join raw r on b.rev=r.rev"))
require_zero(one("select count(*) from tied t semi join raw r on t.rev=r.rev"))
db.execute("""create temp table fresh as with selected as (
 select *,count(*) over(partition by pid) as ties from raw
 qualify row_number() over(partition by pid order by rev)=1)
 select r.pid page_id,r.rev,r.ts,r.parent,r.nbytes,r.quality,r.digest,r.kind,r.ties,f.flag,
 case when f.flag is null then 'no_event' when f.flag<>'candidate' then f.flag
      when r.ties<>1 then 'tied' when r.ts<>f.ts or r.rev<>f.rev then 'revision_conflict'
      when r.quality<>'ok' then 'bad_body' when r.kind='no_directive' then 'three_key_text'
      when r.kind in ('direct','qualified') then r.kind else 'uncertain' end as outcome
 from selected r left join anchor f on f.page_id=r.pid;
 create view expected as select * from base union all select * from fresh""")
added=one('select count(*),count(distinct page_id),sum(ties),countif(ties>1) from fresh')
assert added[0]==added[1] and added[2]==total
outcomes=dict(db.execute('select outcome,count(*) from fresh group by outcome').fetchall())
rebuilt=elapsed()
# The later snapshot is used only after reconstruction. Compare all fields,
# including nulls, in four disjoint partitions. No sorted snapshot is created.
target=Path('population/xml1356_months18.parquet')
pinned(target,spec['target'])
db.execute(f"create view actual as from '{target}'")
cols=[x[0] for x in db.execute('describe actual').fetchall()]
assert len(cols)==11 and [x[0] for x in db.execute('describe expected').fetchall()]==cols
def payload(alias):return '('+','.join(alias+'.'+k for k in cols[1:])+')'
parts=[]
for bucket in range(4):
    def part(v):return f'(select * from {v} where hash(page_id)%4={bucket})'
    result=one(f"""select count(*),countif(x.page_id is null),countif(y.page_id is null),
      countif({payload('x')} is distinct from {payload('y')})
      from {part('expected')} x full join {part('actual')} y using(page_id)""")
    require_zero(result[1:])
    parts.append(result)
assert sum(row[0] for row in parts)==spec['prior_counts'][0]+added[0]==one('select count(*) from actual')[0]
verified=elapsed()
# Isolated in-memory negative controls exercise the validators only.
tests=[]
try:exact(b'bad',spec['base'])
except ValueError:tests.append('wrong_sha256')
try:require_zero(one("""select count(*) from (select rev from raw limit 1) a semi join raw b using(rev)"""))
except ValueError:tests.append('duplicate_revision')
try:require_zero(one("""select countif(ts>='2025-02-01') from (select timestamp '2025-02-01' ts)"""))
except ValueError:tests.append('cutoff_inclusive')
try:require_zero(one("""select countif((1,NULL::varchar) is distinct from (1,''))"""))
except ValueError:tests.append('null_vs_empty')
assert len(tests)==4
db.close()
print(json.dumps(dict(node='gpu04',duckdb=duckdb.__version__,added=added[0],tied_pages=added[3],
    groups=outcomes,columns=cols,partitions=parts,negative_controls=tests,
    seconds=dict(ingest=ingested,rebuild=round(rebuilt-ingested,3),compare=round(verified-rebuilt,3)),
    memory_limit='9GB',threads=2,spill=False)))
