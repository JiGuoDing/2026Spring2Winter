"""Retrospective February diagnostic. This module may not supply membership or heat features."""
from reverse_opening29 import execute,pins,save,sha,D,R,P,json,gzip,encoded,digest,sys
OUT=R/'frame_after29.json'
DETAIL=P/'tail3108/post_only29.jsonl.gz'
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
for name,h in args.items():assert digest(root/name)==h,name
roster=root/'rosters/feb01/roster_verified.json'
meta=json.loads(roster.read_bytes())
assert meta['complete']
parts=[]
for k,h in meta['parts'].items():
    p=roster.parent/k
    assert digest(p)==h
    parts.append(str(p))
c=duckdb.connect(config={'threads':3,'memory_limit':'10GB','temp_directory':''})
q=c.execute
q("create temp table b as select page_id,rev,title,nbytes,body,route from 'childguard3108/combined.parquet'")
q('create temp table f as select * from read_parquet(?) semi join b using(page_id)',[parts])
q('''create temp table t as select b.*, f.page_id is null as missing, f.rev as after_rev,
  case when f.page_id is null then 'missing_id'
       when f.ns<>0 then 'not_main' when f.is_redirect then 'redirect'
       when not f.is_wikitext or f.nbytes<=0 then 'not_article'
       when b.rev<>f.rev then 'different_revision'
       when b.nbytes<>f.nbytes then 'different_length'
       when b.title<>f.title then 'different_title'
       else 'equal' end as after_state
 from b left join f using(page_id);
 create temp table u as from t where after_state<>'equal';
 create temp table events as select page_id,rev,parent,entity,action,ts,title,ns
 from 'partitions/events/2025-02.parquet' where ts>='2025-02-01' and ts<='2025-02-01 09:31:21';
 create temp table direct as select u.page_id,count(*) as action_rows,
  count(*) filter(e.entity='revision' and e.parent=u.rev) as direct_children,
  count(*) filter(e.entity='revision' and e.rev=u.after_rev) as head_events
 from u join events e using(page_id) group by 1''')
q('''create temp table reverse_refs as select r.rev,r.page_id as alt,r.ns as alt_ns,r.title as alt_title,
  r.is_redirect as alt_redirect from read_parquet(?) r semi join u using(rev)''',[parts])
assert q('select count(*),count(distinct page_id),count(distinct rev) from t').fetchone()==(6945523,)*3
assert q('select count(*) from reverse_refs').fetchone()==q('select count(distinct rev) from reverse_refs').fetchone()
q('''create temp table d as select u.page_id,u.rev,u.after_state,u.after_rev,u.body,
 coalesce(a.action_rows,0) as action_rows,coalesce(a.direct_children,0) as direct_children,
 coalesce(a.head_events,0) as head_events,r.alt,r.alt_ns,r.alt_title,r.alt_redirect
 from u left join direct a using(page_id) left join reverse_refs r using(rev)''')
totals=dict(q('select after_state,count(*) from t group by 1').fetchall())
summary=q('''select after_state,count(*),countif(action_rows>0),countif(direct_children>0),
 countif(head_events>0),countif(alt<>page_id) from d group by 1 order by 1''').fetchall()
others=q('''select page_id,rev,after_state,after_rev,alt,alt_ns,alt_title,alt_redirect
 from d where page_id>79099287 order by page_id''').fetchall()
held=q('''select count(*),count(f.page_id),countif(f.ns=0 and f.is_redirect),countif(f.ns=0 and not f.is_redirect and f.is_wikitext and f.nbytes>0)
 from 'exclusion3108/todo_safe.parquet' h left join read_parquet(?) f using(page_id)''',[parts]).fetchone()
assert held[0]==3869
obj=q("select * from d order by page_id")
cols=[x[0] for x in obj.description]
print(json.dumps(dict(footer=meta['dump_footer'],compared=6945523,counts=totals,
    comparison_columns=['after_state','n','any_event','direct_child','after_revision_event','same_rev_other_id'],
    comparisons=summary,above_xml_range=others,held_count_found_redirect_article=held,
    fields=cols,details=obj.fetchall()),separators=(',',':')))
"""

def run(check):
    assert __debug__
    files={k:h for k,h in pins().items() if k.startswith('childguard3108/')}
    files.update({'exclusion3108/todo_safe.parquet':'42c9220a87699df8d4f85a12722ff9ca3de163d07fa5a2375de42967d08e44d8',
        'rosters/feb01/roster_verified.json':'34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a',
        'partitions/events/2025-02.parquet':'3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e'})
    post=execute('gpu04',QUERY,files)
    records=post.pop('details')
    assert len(records)==len(set(r[0] for r in records))==post['compared']-post['counts']['equal']
    assert sum(post['counts'].values())==6945523 and post['footer'].endswith('2025-02-01  9:31:21')
    data=gzip.compress(b''.join(encoded(dict(zip(post['fields'],r,strict=True))) for r in records),mtime=0)
    post.update(inputs=files,script=sha(D/'frame_after29.py'),details_sha256=digest(data),
        diagnostic_only=True,used_for_selection=False,draw_allowed=False,integrated=False,
        limits='The table footer is not a row observation clock. Events through that time are contextual diagnostics, not evidence of the opening state.')
    if check:assert OUT.read_bytes()==encoded(post) and DETAIL.read_bytes()==data
    else:save(DETAIL,data);save(OUT,encoded(post))
    print(post['counts'],post['comparisons'],post['above_xml_range'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--check'])
