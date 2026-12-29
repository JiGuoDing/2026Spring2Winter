"""Re-read only the required non-main titles in memory. Publish comparison flags, never raw names."""
import gzip,re
for f,k in [('exclusion324/reviewed_safe.parquet','queue'),('heldIdentity72/held.parquet','held'),
 ('log27/log.jsonl.gz','log'),('population/jan22_31.parquet','events')]:
    assert digest(Path(f))==arg[k]
c.execute("""create temp table g as select h.* from 'heldIdentity72/held.parquet' h join
 'exclusion324/reviewed_safe.parquet' s using(page_id) where s.in_fixed and s.finding='unresolved'
 and h.last_space>0 and h.dec_ns=h.jan_ns and h.jan_ns=h.last_space""")
ids={r[0]:r[1:] for r in rows('select page_id,last_title,last_space,jan_rev,dec_rev from g')}
assert len(ids)==57
prefix=b'INSERT INTO '+bytes([96])+b'page'+bytes([96])+b' VALUES '
pat=re.compile(rb"\(([0-9]+),(-?[0-9]+),'((?:[^'\\]++|\\.)*)',([01]),[01],[0-9.eE+-]+,'[0-9]{14}',(?:NULL|'[0-9]{14}'),([0-9]+),([0-9]+),(NULL|'[A-Za-z0-9_.-]+'),(?:NULL|'[^']*')\)([,;])")
wanted=re.compile(rb"\((?:"+b'|'.join(str(i).encode() for i in sorted(ids))+rb"),")
def extract(f,k,pos):
    assert digest(Path(f))==arg[k]
    names={}
    with gzip.open(f,'rb') as src:
        for line in src:
            if not line.startswith(prefix):continue
            for hit in wanted.finditer(line):
                m=pat.match(line,hit.start())
                if not m:continue
                pid=int(m[1])
                if int(m[2])!=ids[pid][1] or int(m[5])!=ids[pid][pos]:continue
                assert pid not in names
                names[pid]=re.sub(rb"\\(['\"\\])",rb"\1",m[3]).decode('utf8')
    assert set(names)==set(ids)
    return names
a=extract('rosters/dec01/enwiki-20241201-page.sql.gz','dec',3)
b=extract('rosters/jan23/enwiki-20250123-page.sql.gz','jan',2)
ns={1:'Talk',2:'User',3:'User_talk',4:'Wikipedia',5:'Wikipedia_talk',6:'File',7:'File_talk',8:'MediaWiki',9:'MediaWiki_talk',
    10:'Template',11:'Template_talk',12:'Help',13:'Help_talk',14:'Category',15:'Category_talk',100:'Portal',101:'Portal_talk',
    118:'Draft',119:'Draft_talk',828:'Module',829:'Module_talk'}
c.execute("create temp table names(page_id bigint,roster_same boolean,agrees boolean,full_name varchar)")
c.executemany("insert into names values (?,?,?,?)",[(pid,a[pid]==b[pid],a[pid]==b[pid]==name,ns[space]+':'+name)
    for pid,(name,space,*_) in ids.items()])
c.execute("""create temp table log as select *,at_utc::timestamp tm from read_json_auto('log27/log.jsonl.gz',sample_size=-1);
create view ev as from 'population/jan22_31.parquet';
create temp table detail as select g.page_id,g.last_space,n.roster_same,n.agrees,
 g.period_main,g.period_changes,g.distinct_spaces,g.last_event=g.proposed_ts last_edit,
 exists(select 1 from ev e where e.page_id=g.page_id and (e.ns is distinct from g.last_space or e.title is distinct from g.last_title)) event_disagrees,
 exists(select 1 from log l where (l.src=n.full_name or l.dst=n.full_name) and l.tm>g.last_event) later_operation,
 exists(select 1 from log l where (l.src=n.full_name or l.dst=n.full_name) and l.tm>='2025-01-22' and l.kind in ('move','merge','import')) competing_log,
 exists(select 1 from ev e where e.page_id<>g.page_id and e.ns=g.last_space and e.title=g.last_title) competing_id
 from g join names n using(page_id)""")
assert one("select count(*),count(distinct page_id) from detail")== (57,57)
obj=dict(rows=57,same=one("select countif(roster_same),countif(agrees) from detail"),
  groups=rows("""select agrees,event_disagrees,later_operation,competing_log,competing_id,count(*)
  from detail group by all order by all"""),draw_allowed=False,used_for_selection=False)
out.mkdir()
dst=out/'detail.parquet'
c.execute(f"copy (from detail order by page_id) to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'定向重读两份期初前名册，核实非主空间名称与日志。仅保存一致性标记，不加入候选',[dst])
