"""Post-freeze comparison. Future records are read only for diagnosis, never for inclusion."""
from land import *
def check():
    frozen=json.loads((R/'openingHistory01.json').read_bytes())['report']
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
source=Path('openingHistory01/opening.parquet')
assert digest(source)==%r
official=json.load(open('rosters/feb01/roster_verified.json'))
files=[]
for name,h in official['parts'].items():
    f=Path('rosters/feb01')/name
    assert digest(f)==h
    files.append(str(f))
c=duckdb.connect(config={'threads':3,'memory_limit':'7GB','preserve_insertion_order':False})
c.execute(f'''create view s as from '{source}';
create temp table feb as select * from read_parquet({files!r}) semi join s using(page_id);
create temp table first_day as select page_id,
        count(*) filter(entity='page' and action='delete') deletions,
        count(*) filter(entity='page' and action='move') moves,
        count(*) filter(entity='page') changes
        from 'partitions/events/2025-02.parquet' where ts<'2025-02-02' group by 1;
create temp table day_edit as select e.page_id,e.rev,e.parent,e.ts,e.nbytes
        from 'partitions/events/2025-02.parquet' e where ts<'2025-02-02' and entity='revision';
create temp table linked as select distinct f.page_id from feb f join day_edit e using(page_id,rev) where f.nbytes=e.nbytes;
create temp table parent_first as select page_id, arg_min(parent,ts) as p from day_edit group by 1;
create temp table audited as
    select s.outcome,s.status,s.page_id,case
        when s.status='deleted' and b.page_id is null then 'deleted_absent'
        when s.status='deleted' then 'deleted_seen'
        when s.status='review' then 'deferred'
        when s.status='outside' then case when b.page_id is null then 'outside_missing' when b.ns=0 then 'outside_to_main' else 'outside_retained' end
        when b.page_id is null and d.deletions>0 then 'missing_with_deletion'
        when b.page_id is null then 'missing_unexplained'
        when b.rev<>s.rev and l.page_id is not null and p.p=s.rev then 'later_edit_parent_matches'
        when b.rev<>s.rev and l.page_id is not null then 'later_edit_parent_uncertain'
        when b.rev<>s.rev then 'revision_unexplained'
        when b.nbytes<>s.nbytes then 'same_rev_length'
        when b.ns<>0 or b.title is distinct from s.title then case when d.moves>0 then 'moved' else 'name_unexplained' end
        when b.is_redirect then 'same_redirect'
        when b.is_wikitext and b.nbytes>0 then 'same_text' else 'same_nontext' end as comparison
    from s left join feb b using(page_id) left join first_day d using(page_id)
         left join linked l using(page_id) left join parent_first p using(page_id)''')
items=c.execute('select outcome,comparison,count(*) from audited group by 1,2 order by 1,2').fetchall()
assert sum(i[2] for i in items)==%d
print(json.dumps(items))
"""%(frozen['sha256'],frozen['rows'])
    rows=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    table={}
    for k,x,n in rows:table.setdefault(k,{})[x]=n
    assert {k:sum(v.values()) for k,v in table.items()}==frozen['outcomes']
    js(R/'opening_postcheck.json',dict(utc=now(),source=frozen['sha256'],table=table,diagnostic_only=True,sample_drawn=False))
    print(table['replayed_main'],table['stable_main'])
if __name__=='__main__':check()
