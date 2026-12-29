"""Intersect only strictly pre-cutoff evidence, independent of the diagnostic February export."""
from land import *
from store_coverage import wait_file,read
def run(n):
    assert n in (60,68,72,84)
    tag=f'xml{n}_months18'
    receipts=wait_file(R/(tag+'_storage.json'),timeout=21600)
    report=read(R/(tag+'.json'))
    pinned=read(R/'openingHistory01.json')['report']
    label=f'bodyMatch{n}'
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,record,digest,preflight
import duckdb
preflight()
xml=Path('population/%s.parquet')
frame=Path('openingHistory01/opening.parquet')
assert digest(xml)==%r and digest(frame)==%r and digest(Path('population/jan22_31.parquet'))==%r
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB','preserve_insertion_order':False})
c.execute(f'''create view x as from '{xml}';
create view r as from '{frame}';
create temp table latest as select e.page_id,e.ts,e.rev,e.parent,e.nbytes,e.content_hash
 from 'population/jan22_31.parquet' e semi join x using(page_id,rev) where entity='revision';
create temp table checks as
 select x.page_id,x.ts,x.rev,x.parent,x.nbytes,x.digest,x.kind,x.quality,r.outcome,r.status,r.origin,
        case when r.page_id is null then 'not_in_union'
             when r.outcome not in ('stable_main','replayed_main') then 'other_or_deferred'
             when x.ties<>1 then 'tied'
             when x.rev is distinct from r.rev then 'version_disagreement'
             when x.quality<>'ok' then 'body_'||coalesce(x.quality,'unknown')
             when x.nbytes is distinct from r.nbytes then 'size_disagreement'
             when x.ts>='2025-01-22' and e.rev is null then 'no_event'
             when e.rev is not null and (x.ts<>e.ts or coalesce(e.parent,0)<>x.parent or x.nbytes is distinct from e.nbytes or
                    e.content_hash is distinct from x.digest) then 'event_disagreement'
             when x.kind in ('direct','qualified') then 'redirect'
             when x.kind='no_directive' then 'text_checked'
             else 'uncertain' end as assessment,
        e.rev is not null as recent_event
 from x left join r using(page_id) left join latest e on x.page_id=e.page_id and x.rev=e.rev''')
assert c.execute("select count(*),count(distinct page_id),count(*) filter(ts>='2025-02-01') from checks").fetchone()==(%d,%d,0)
items=c.execute("select outcome,assessment,count(*) from checks group by 1,2 order by 1,2").fetchall()
detail={}
for k,sub,num in items:detail.setdefault(k or 'not_in_union',{})[sub]=num
label=%r
folder=ROOT/label
folder.mkdir()
p=folder/'matched.parquet'
c.execute(f"copy checks to '{p}' (format parquet,compression zstd)")
recent=c.execute("select count(*) from checks where recent_event and assessment='text_checked'").fetchone()[0]
counts=dict(c.execute("select assessment,count(*) from checks group by 1").fetchall())
assert sum(counts.values())==%d
obj=dict(archives=%d,opening_source=digest(frame),xml_source=digest(xml),counts=counts,detail=detail,
    text_with_guard_event=recent,matched_sha256=digest(p),sample_drawn=False,full_history_verified=False)
f=folder/'results.json'
with f.open('x') as out:json.dump(obj,out,indent=2)
ack=record(label,[f,p],'冻结的存续状态表与期初正文证据','核验当时版本、正文和过渡期父链，未使用事后名册')
print(json.dumps(dict(report=obj,manifest=ack['manifest'])))
"""%(tag,report['opening_sha256'],pinned['sha256'],read(R/'bridge_events.json')['sha256'],report['opening_ids'],report['opening_ids'],label,report['opening_ids'],n)
    data=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    js(R/(label+'.json'),dict(utc=now(),**data))
    print(now(),data['report']['counts'],flush=True)
if __name__=='__main__':run(int(sys.argv[1]))
