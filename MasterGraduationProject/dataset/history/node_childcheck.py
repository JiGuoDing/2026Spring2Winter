"""Post-hoc cross-check only. Report every version disagreement without changing membership."""
for path,key in [(f'bridgegap{n}/combined.parquet','combined'),(f'bridgegap{n}/reviewed.parquet','reviewed'),
    (f'bridgegap{n}/decisions.parquet','decisions'),('integrate228/reviewed.parquet','fixed')]:
    assert digest(Path(path))==arg[key]

for path,k in [(f'childguard{n}/blocked.parquet','blocked'),(f'childguard{n}/combined.parquet','final'),
        (f'checkgap{n}/comparison.parquet','comparison')]:
    assert digest(Path(path))==arg[k]
ref=Path('rosters/feb01/roster_verified.json')
assert digest(ref)==arg['feb'] and read(ref)['complete']
parts=[]
for name,h in read(ref)['parts'].items():
    p=ref.parent/name
    assert digest(p)==h
    parts.append(str(p))
files=[]
for key in ('2025-01','2025-02'):
    pin,=ROOT.glob('UPLOAD_SHA256_*_events_'+key+'.txt')
    p=f'partitions/events/{key}.parquet'
    assert digest(Path(p))+'  '+ROOT.name+'/'+p in pin.read_text().splitlines()
    files.append(p)
c.execute(f"""create view q as from 'childguard{n}/blocked.parquet';
create view b as from 'childguard{n}/combined.parquet';
create view d as from 'bridgegap{n}/decisions.parquet';
create view old as from 'checkgap{n}/comparison.parquet';
create temp table ids as select page_id from q union select page_id from d where finding in ('not_covered','text_checked');
create temp table feb as from read_parquet({parts!r}) semi join ids using(page_id);
create temp table t as select b.page_id,b.title,b.rev,b.nbytes,b.body,q.page_id is not null blocked,
 d.page_id is not null from_review,f.rev export_rev,f.ns,f.is_redirect,f.is_wikitext,
 f.title=b.title same_title,f.rev=b.rev and f.nbytes=b.nbytes same_version
 from 'bridgegap{n}/combined.parquet' b semi join ids using(page_id) left join q using(page_id)
 left join d using(page_id) left join feb f using(page_id);
create temp table recent as select page_id,rev,parent,ts,ns,title,content_hash from read_parquet({files!r})
  where ts>='2025-01-22' and ts<'2025-02-02' and entity='revision';
create temp table paths as with recursive roots as (
 select t.page_id,t.rev base,t.export_rev,r.rev,r.parent,r.ts,r.page_id event_id,1 hops
 from t join recent r on t.export_rev=r.rev where not t.same_version
 union all
 select s.page_id,s.base,s.export_rev,r.rev,r.parent,r.ts,r.page_id,s.hops+1
 from roots s join recent r on r.rev=s.parent where s.parent<>s.base and s.hops<64 and r.ts<=s.ts)
 select page_id,max(hops) hops,bool_or(parent=base) connected,bool_or(ts<'2025-02-01') before_cutoff,
 bool_or(page_id<>event_id) different_id from roots group by 1;
create temp table comparison as select t.*,p.* exclude(page_id) from t left join paths p using(page_id)""")
assert one('select count(*),count(distinct page_id) from t')==(one('select count(*) from ids')[0],)*2
assert one('select count(*) from q join b using(page_id)')==(0,)
assert one('select count(*) from t join old using(page_id) where t.export_rev is distinct from old.export_rev')==(0,)
obj=dict(groups=rows("""select blocked,from_review,count(*),countif(ns=0 and not is_redirect and is_wikitext),
 countif(same_title),countif(same_version) from comparison group by all order by all"""),
 paths=rows("""select blocked,from_review,connected,before_cutoff,different_id,hops,count(*)
 from comparison where not coalesce(same_version,false) group by all order by all"""),
 flagged=one("""select count(*) from comparison where not blocked and not coalesce(same_version
 or (connected and not before_cutoff),false)""")[0],used_for_selection=False,draw_allowed=False)
out.mkdir()
p=out/'comparison.parquet'
c.execute(f"copy comparison to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'以二月名册反查父版本，列出异号子修订和生效时间，只作核对',[p])
