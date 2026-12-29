"""Read the closed, nonoverlapping projections directly; never write candidate rows."""
from body_checkpoint import *
from land import remote
import base64,subprocess
def run():
    base=load_json(R/'childguard228.json')['report']
    pins=[]
    for i in range(231,253):
        ref=verify(i)
        f=home/(ref['job']+'.tsv.gz')
        pins.append((i,ref['lo'],ref['hi'],sha(f),ref['counts']['opening_rows'],base64.b64encode(f.read_bytes()).decode()))
    assert sum(x[4] for x in pins)==403216
    code="""import sys,json,base64,gzip,io,hashlib
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
c=duckdb.connect(config={'threads':2,'memory_limit':'4GB'})
assert digest(Path('childguard228/combined.parquet'))==%r
assert digest(Path('childguard228/held_all.parquet'))==%r
c.execute('create temp table x(page_id bigint,rev bigint,ts timestamp,parent bigint,nbytes bigint,quality varchar,digest varchar,kind varchar)')
for i,lo,hi,h,k,b in %r:
    buf=base64.b64decode(b)
    assert hashlib.sha256(buf).hexdigest()==h
    records=[line.split('\\t') for line in gzip.decompress(buf).decode('ascii').splitlines()]
    assert len(records)==k and all(len(row)==8 and lo<=int(row[0])<=hi for row in records)
    columns=[[x or None for x in col] for col in zip(*records)]
    if k:c.execute('insert into x select '+','.join(['unnest(?::varchar[])']*8),columns)
assert c.execute("select count(*),count(distinct rev),countif(ts>='2025-02-01') from x").fetchone()==(403216,403216,0)
c.execute(\"\"\"create temp table y as select *,count(*) over(partition by page_id) as ties from x
 qualify row_number() over(partition by page_id order by rev)=1;
 create view b as from 'childguard228/combined.parquet';
 create view t as from 'childguard228/held_all.parquet';
 create temp table p as select y.page_id,b.body,b.cohort,b.recency,b.size_bin,coalesce(b.heat_band,-1) as band,
 case when y.ties<>1 then 'same_second'
      when y.rev<>b.rev or y.nbytes is distinct from b.nbytes then 'version_or_size'
      when y.quality<>'ok' or y.digest is null then 'body_issue'
      when y.kind in ('direct','qualified') then 'redirect'
      when y.kind='no_directive' then 'same_version_size_text' else 'unknown' end result
 from y join b using(page_id)\"\"\")
assert c.execute("select count(*) from p where body<>'not_covered'").fetchone()==(0,)
def rows(sql):return c.execute(sql).fetchall()
print(json.dumps(dict(unique_pages=rows('select count(*) from y')[0][0],overlap=rows('select count(*) from p')[0][0],
 held=rows('select count(*) from t join y using(page_id)')[0][0],counts=dict(rows('select result,count(*) from p group by 1')),
 by_recency=rows('select recency,count(*),countif(result=\\'same_version_size_text\\') from p group by 1 order by 1'),
 by_heat=rows('select band,count(*),countif(result=\\'same_version_size_text\\') from p group by 1 order by 1'))))
"""%(base['combined_sha256'],base['held_all_sha256'],pins)
    obj=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
          input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert sum(obj['counts'].values())==obj['overlap']==sum(r[1] for r in obj['by_heat'])
    obj.update(pins=[list(r[:5]) for r in pins],base=base['combined_sha256'],membership_changed=False,full_history=False,
        precheck_only=True,sample_drawn=False)
    path=R/'increment231_252.json'
    if not path.exists():js(path,obj)
    assert load_json(path)==obj
    print(obj['counts'])
if __name__=='__main__':run()
