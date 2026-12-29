"""Audit every provisional version against the complete main namespace, separately by date and ID."""
for f,k in [(f'refresh{n}/revised.parquet','updated'),(f'lineage{n}/dated.parquet','dated'),
    ('stub23/info.json','meta'),('population/prefix_018.parquet','prefix'),('age52/older.parquet','older'),
    (f'population/xml{n}_months18.parquet','current'),(f'timeline{n}/moved.parquet','timeline'),
    (f'ancestry{n}/ownership.parquet','ancestry')]:
    assert digest(Path(f))==arg[k]
files=[]
for i in range(1,28):
    v=arg['files'][str(i)]
    f=Path(f'stubmain/part{i:02}.parquet')
    meta=f.with_suffix('.json')
    assert digest(f)==v['sha256'] and digest(meta)==v['meta']
    assert v['source']==read(meta)['source']==read('stub23/info.json')['parts'][f'subset{i:02}.jsonl.gz']['source']
    files.append(str(f))
days=[]
for m in ['2024-11','2024-12','2025-01']:
    tag='nov24' if m=='2024-11' else 'events_'+m
    proof,=ROOT.glob('UPLOAD_SHA256_*_'+tag+'.txt')
    path='partitions/events/'+m+'.parquet'
    assert digest(Path(path))+'  '+ROOT.name+'/'+path in proof.read_text().splitlines()
    days.append(path)
c.execute(f"""create temp table m as from read_parquet({files!r});
 create temp table p as select page_id,rev,owner_flag,nbytes,cohort,body from 'refresh{n}/revised.parquet';
 create temp table changes as select p.*,m.rev m_rev,m.parent m_parent,m.ts m_ts,m.nbytes m_bytes,m.redirect,m.wiki
    from p left join m using(page_id)
    where m.rev is distinct from p.rev or m.nbytes is distinct from p.nbytes or m.redirect or not m.wiki;
 create temp table ev as select page_id,rev,ts,parent,nbytes from read_parquet({days!r})
   where entity='revision' and ts>='2024-11-03' and ts<'2025-02-01' and rev is not null;
 create temp table cmp as select z.*,coalesce(a.ts,o.ts,x.ts,b.ts,d.ts,u.ts) ts,ev.page_id stub_event_id,ev.ts stub_event_time,
   ev.nbytes=z.m_bytes and coalesce(ev.parent,0)=z.m_parent and ev.ts=z.m_ts as event_matches
   from changes z left join ev a using(page_id,rev)
   left join 'ancestry{n}/ownership.parquet' o using(page_id,rev)
   left join 'population/xml{n}_months18.parquet' x using(page_id,rev)
   left join 'population/prefix_018.parquet' b using(page_id,rev)
   left join 'lineage{n}/dated.parquet' d using(page_id,rev)
   left join 'age52/older.parquet' u using(page_id,rev)
   left join ev on ev.rev=z.m_rev;
 create temp table assessed as select *,case when m_rev is null then 'missing_main'
   when rev=m_rev then 'role_or_length' when ts is null then 'unknown_time'
   when ts<m_ts then 'stub_later' when ts=m_ts then 'tied' else 'candidate_later' end finding from cmp""")
assert one('select count(*),count(distinct page_id),count(distinct rev) from m')==(arg['main'],)*3
assert one("select count(*) from m where ts is null or ts>='2025-02-01'")== (0,)
assert one('select count(*),count(distinct page_id) from assessed')==(one('select count(*) from changes')[0],)*2
views=[]
for key,v in read('stub23/info.json')['parts'].items():
    path=Path('stub23')/key
    assert digest(path)==v['sha256']
    views.append(str(path))
c.execute(f"""create temp table test as from read_json_auto({views!r},sample_size=-1,format='newline_delimited') where ns=0""")
assert one("""select count(*) from (select page_id,rev,parent,ts,nbytes,redirect,model='wikitext' from test
  except all select page_id,rev,parent,ts,nbytes,redirect,wiki from m)""")== (0,)
total=one('select count(*) from p')[0]
diff=counts('select finding,count(*) from assessed group by 1')
obj=dict(rows=total,main=arg['main'],independent_parser_checked=one('select count(*) from test')[0],
    same_version_size_role=total-sum(diff.values()),differences=diff,
    later_columns='original_owner_flag same_owner_event other_owner_event metadata_match pages',
    later=rows("""select owner_flag,stub_event_id=page_id,stub_event_id<>page_id,event_matches,count(*)
      from assessed where finding='stub_later' group by all order by all"""),
    review=rows("""select finding,cohort,owner_flag,count(*),count(*)filter(body='text_checked') from assessed
      where finding<>'candidate_later' group by all order by all"""),
    membership_changed=False,draw_allowed=False)
out.mkdir()
dst=out/'changes.parquet'
c.execute(f"copy assessed to '{dst}' (format parquet,compression zstd)")
obj['sha256']=digest(dst)
publish(obj,'对照一月全部主空间修订元数据，对不同时点、缺页、角色变化及反向版本分别计数，未把较新版本直接作为期初结果',[dst])
