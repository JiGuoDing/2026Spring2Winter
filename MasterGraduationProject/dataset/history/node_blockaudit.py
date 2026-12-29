"""Re-read the January bytes on the destination. Compare all 52 hashes with the monthly event record."""
import bz2,hashlib,xml.etree.ElementTree as ET
root=Path('janblocks612')
assert digest(root/'manifest.json')==arg['blocks']
objects=read(root/'manifest.json')['entries']
assert len(objects)==len(set(x['page_id'] for x in objects))==52
for k,name in [('evidence','ownertrace612/evidence.parquet'),('ops','log27/log.jsonl.gz'),
               ('frame','childguard636/combined.parquet'),('current','population/xml636_months18.parquet')]:
    assert digest(Path(name))==arg[k]
data=[]
for item in objects:
    p=root/item['block']
    assert p.parent==root and digest(p)==item['block_sha256']
    xml=bz2.decompress(p.read_bytes())
    left=xml.index(b'<page>')
    end=xml.rindex(b'</page>')+len(b'</page>')
    page,=[p for p in ET.fromstring(b'<pages>'+xml[left:end]+b'</pages>') if p.findtext('id')==str(item['page_id'])]
    rev,=page.findall('revision')
    text=rev.findtext('text').encode()
    assert hashlib.sha256(text).hexdigest()==item['raw_sha256']
    assert int(hashlib.sha1(text).hexdigest(),16)==int(item['sha1'],36)==int(rev.findtext('sha1'),36)
    assert page.find('redirect') is None and page.findtext('ns')=='0' and rev.findtext('model')=='wikitext'
    assert int(rev.findtext('id'))==item['revision'] and rev.findtext('timestamp')==item['ts']
    data.append((item['page_id'],item['revision'],item['ts'],int(rev.findtext('parentid') or 0),
        page.findtext('title').replace(' ','_'),len(text),item['sha1'].zfill(31)))
c.execute("create temp table blocks(page_id bigint,rev bigint,ts timestamp,parent bigint,title varchar,nbytes bigint,sha1 varchar)")
c.executemany("insert into blocks values (?,?,?,?,?,?,?)",data)
files={Path('partitions/events/'+m+'.parquet'):h for m,h in arg['base'].items()}
for name in arg['groups']:
    for line in (ROOT.parent/name).read_text().splitlines():
        h,rel=line.split('  ',1)
        if not rel.endswith('.parquet'):continue
        p=Path(rel).relative_to(ROOT.name)
        assert p.parent==Path('history289/events') and p not in files
        files[p]=h
months={x['ts'][:7] for x in objects}|{'2025-01'}
paths=[]
for p,h in files.items():
    if p.stem in months:
        assert digest(p)==h
        paths.append(str(p))
assert len(paths)==len(months)
c.execute(f"""create temp table ev as select page_id,entity,action,rev,ts,parent,nbytes,content_hash,ns,title
 from read_parquet({sorted(paths)!r},union_by_name=true)
 where ts<'2025-02-01' and ((entity='revision' and rev in (select rev from blocks)) or ts>='2025-01-22');
 create temp table ops as select src,dst,at_utc::timestamp t,kind,log_id from read_json_auto('log27/log.jsonl.gz',sample_size=-1)
 where at_utc::timestamp>='2025-01-22' and at_utc::timestamp<'2025-02-01';
 create temp table proof as select b.page_id,b.rev,a.event_id,
 e.page_id=a.event_id and b.ts=e.ts and b.nbytes=e.nbytes and b.parent=coalesce(e.parent,0)
 and b.sha1=e.content_hash as event_match,
 f.title=b.title and f.nbytes=b.nbytes and f.body='not_covered' as candidate_match,
 x.page_id as xml_id,x.page_id=a.event_id and x.digest=b.sha1 and x.ts=b.ts and x.nbytes=b.nbytes
 and coalesce(x.parent,0)=b.parent as xml_match,
 (select count(*) from ev j where j.ts>='2025-01-22' and j.page_id=b.page_id) id_events,
 (select count(*) from ev j where j.ts>='2025-01-22' and j.page_id=a.event_id) rival_events,
 (select count(*) from ev j where j.ts>='2025-01-22' and j.ns=0 and j.title=b.title) title_events,
 (select count(*) from ops o where o.src=b.title or o.dst=b.title) title_ops
 from blocks b join 'ownertrace612/evidence.parquet' a using(page_id,rev)
 join ev e on e.rev=b.rev and e.entity='revision'
 left join 'childguard636/combined.parquet' f on f.page_id=b.page_id and f.rev=b.rev
 left join 'population/xml636_months18.parquet' x on x.rev=b.rev""")
assert one("select count(*),count(distinct page_id) from proof")== (52,52)
obj=dict(checked=52,eligibility_changed=False,draw_allowed=False,
 matches=one("select countif(event_match),countif(candidate_match),count(xml_id),countif(xml_match) from proof"),
 gap=one("""select countif(id_events>0),countif(rival_events>0),countif(title_events>0),countif(title_ops>0),
 countif(id_events+rival_events+title_events+title_ops=0) from proof"""))
out.mkdir()
p=out/'proof.parquet'
c.execute(f"copy (from proof order by page_id) to '{p}' (format parquet,compression zstd)")
obj['sha256']=digest(p)
publish(obj,'从 1 月正文块重算内容摘要，按修订号与事件及第 636 包交叉核验，单独复核 1 月 22 日至月底的归属线索',[p])
