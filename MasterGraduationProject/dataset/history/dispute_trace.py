"""Follow the exact 732 checkpoint without touching review tables or sampling rules.

Read pinned small projections in memory. Only aggregate counts, fingerprints and
public exception IDs enter the local receipt. Everything after Feb 1 is an
explicitly separate retrospective check, never input to membership decisions.
"""
from pathlib import Path
import bisect, csv, hashlib, json, subprocess, sys, re
from collections import Counter, defaultdict

D=Path(__file__).resolve().parent
R=D/'results'
P=D/'private'
ROOT='/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
sys.path.append(str(D.parents[1]/'design/research/public_data_audit_20261224/.deps'))
import duckdb

def sha(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':'),default=str).encode()).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def report(tag):
    obj=read(R/(tag+'.json'))
    return obj.get('report',obj)

def query(host,body,payload):
    assert host in ('gpu04','gpu05')
    preamble="""import json,sys,socket,hashlib
from pathlib import Path
sys.path.insert(0,'runtime/python313')
def sha(path):
    with path.open('rb') as src:
        return hashlib.file_digest(src,'sha256').hexdigest()
host,base,payload=%r
assert socket.gethostname().split('.')[0]==host and Path.cwd()==Path(base)
"""%((host,ROOT,payload),)
    proc=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15',host,
        f'cd {ROOT} && nice -n 18 /data1/jgd/software/miniconda3/bin/python -B -'],
        input=(preamble+body).encode(),stdout=subprocess.PIPE,check=True,timeout=120)
    return json.loads(proc.stdout)

FETCH="""
import duckdb
c=duckdb.connect(config={'threads':1,'memory_limit':'384MB','temp_directory':''})
for table,(name,pin) in payload.items():
    f=Path(name+'.parquet')
    assert sha(f)==pin
    c.execute(f"create view {table} as from '{f}'")
c.execute('''create temp table frozen as select page_id from old_review where in_fixed and finding='unresolved';
create temp table current_set as select page_id from new_review where in_fixed and finding='unresolved';
create temp table activity as select l.page_id,count(*) total,countif(l.entity='page' and l.action='create') births,
 countif(l.entity='revision') revisions,min(l.ts) first_seen,max(l.ts) last_seen
 from ledger l semi join frozen using(page_id) group by 1''')
for ids,table in [('frozen','oldflags'),('current_set','newflags')]:
    assert c.execute(f"select count(*) from {ids} full join {table} using(page_id) where {ids}.page_id is null or {table}.page_id is null").fetchone()==(0,)
rows=c.execute('''select f.page_id,coalesce(a.quality,'no_xml'),a.history_edits,
 b.finding,b.in_fixed,coalesce(g.quality,'no_xml'),h.dec_rev,h.jan_rev,
 h.last_space,h.last_event,h.prior_code,
 x.total,x.births,x.revisions,p.other_id,p.log_id,p.kind,i.old_id,i.deletion,i.movement,
 d.prior,d.assessment,d.first_edit,d.seen,d.rebuilt
 from frozen f join oldflags a using(page_id) join new_review b using(page_id)
 left join newflags g using(page_id) join held h using(page_id)
 left join activity x using(page_id) left join peers p using(page_id)
 left join incident i using(page_id) left join historical d using(page_id)
 order by f.page_id''').fetchall()
assert len(rows)==len(set(x[0] for x in rows))==1809
assert c.execute("select count(*) from ledger where ts>='2025-02-01' or ts is null").fetchone()==(0,)
print(json.dumps([rows,c.execute("select count(*) from current_set anti join frozen using(page_id)").fetchone()[0]],default=str))
"""

# Only probe exact IDs via the page and time index. Verify receipts and SQLite
# digests, not the multi-GB full-text blocks. No body extraction or bulk replay.
PROBE="""
import sqlite3
data=[]
digests=[]
for job,proof,h,ids in payload:
    name=Path(proof)
    assert name.parent==Path('.') and sha(name)==h
    index=Path('shards')/job/'index.sqlite'
    assert index.resolve()==Path(base)/index
    members={k:v for v,k in (s.split('  ',1) for s in name.read_text().splitlines())}
    pin=members[str(Path(base).name+'/'+str(index))]
    assert sha(index)==pin
    digests.append([job,pin])
    conn=sqlite3.connect(index.resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        conn.execute('pragma query_only=on')
        for page in ids:
            evidence=conn.execute('''select rev,ts,parent,bytes,status,digest from revision indexed by page_time
                 where page=? order by ts,rev''',(page,)).fetchall()
            data.append((page,evidence))
    finally:
        conn.close()
print(json.dumps([data,digests]))
"""

def collect(n):
    assert n>=732 and (n-732)%24==0
    pins={}
    for tag,checkpoint in [('old',732),('new',n)]:
        s=report(f'review_status{checkpoint}')
        life=report(f'lifecross{checkpoint}')
        x=report(f'exclusion{checkpoint}')
        assert s['continuous']==checkpoint and s['fixed_2348']==x['fixed']
        assert life['fixed']==s['fixed_2348']['unresolved']
        assert x['reviewed_safe_sha256']==life['inputs']['safe']
        assert x['todo_safe_sha256']==s['todo_sha256']==life['inputs']['queue']
        pins[tag+'_review']=[f'exclusion{checkpoint}/reviewed_safe',x['reviewed_safe_sha256']]
        pins[tag+'flags']=[f'lifecross{checkpoint}/flags',life['tables']['flags']]
    pins.update(held=['heldIdentity72/held',life['inputs']['held72']],
                ledger=['queuehistory564/selected',life['inputs']['ledger']],
                historical=['creationaudit252/diagnosis',report('creationaudit252')['sha256']],
                peers=['gapfollow636/checks',report('gapfollow636')['tables']['checks']],
                incident=['incident156/evidence',report('incident156')['sha256']])
    rows,added=query('gpu04',FETCH,pins)
    assert len(rows)==1809 and sum(r[3]=='unresolved' for r in rows)+added==life['fixed']
    assert all(r[4] and (r[13] or 0)==r[2] for r in rows)
    return pins,rows,added

def routes(n,records):
    cat=report(f'catalog_xml{n}_months18')
    inventory=R/'annual_archive_routes.csv'
    assert sha(inventory)==report('route_coverage540')['inventory_sha256']
    with inventory.open(encoding='utf-8-sig') as src:
        ranges=sorted((int(row['start_page']),int(row['end_page']),row['file'])
                      for row in csv.DictReader(src) if row['kind']=='range')
    assert all(x[1]<y[0] for x,y in zip(ranges,ranges[1:]))
    split=set(cat['revision_pieces_pending'])
    installed={x['file']:x for x in cat['routes']}
    assert len(installed)==n+2
    out={}
    for r in records:
        i=bisect.bisect_right(ranges,(r[0],10**10,'z'))-1
        lo,hi,name=ranges[i]
        if r[0] in split:state='split'
        elif i<0 or r[0]>hi:state='absent_interval'
        elif name in installed:
            x=installed[name]
            assert x['lo']==lo and x['hi']==hi
            state='ordinary' if x['storage']=='sqlite+zstd' else 'legacy'
        else:state='overlap' if any(lo<=j<=hi for j in split) else 'unprocessed'
        out[r[0]]=(state,installed.get(name) if state=='ordinary' else None)
    return out

def xml_probe(ids,routing):
    jobs=defaultdict(list)
    for pid in ids:
        state,x=routing[pid]
        if state!='ordinary':continue
        job=x['directory'].split('/')[-1]
        assert re.fullmatch('p[0-9]+',job) and x['directory']==ROOT+'/shards/'+job
        proof=read(P/'expansion'/(job+'.proof'))
        assert proof['sha256']==x['source_sha256'] and proof['file']==x['file']
        assert x['manifests'][-1]=='phase2_20261225/'+proof['receipt']
        jobs[(x['host'],job,proof['receipt'],proof['proof_sha256'])].append(pid)
    evidence={}
    allpins=[]
    for host in ('gpu04','gpu05'):
        tasks=[[j,f,h,sorted(p)] for (a,j,f,h),p in sorted(jobs.items()) if a==host]
        if not tasks:continue
        actual,pins=query(host,PROBE,tasks)
        allpins+=pins
        for pid,versions in actual:
            assert pid not in evidence and all('2025-02-01'<=v[1]<'2025-03-08' for v in versions)
            evidence[pid]=versions
    assert set(evidence)=={pid for pid in ids if routing[pid][0]=='ordinary'}
    return evidence,allpins

def summary(rows,routing):
    by=Counter()
    for row in rows:
        pid,quality,_,finding,_,newquality,dec,jan,ns,ts,prior,total,creates,edits,*_=row
        if edits:kind='visible_edit'
        elif total==1 and creates==1:kind='only_creation'
        elif total:kind='no_visible_edit'
        else:kind='not_in_ledger'
        by[(quality,routing[pid][0],kind,finding,newquality if finding=='unresolved' else 'not_in_review')]+=1
    return [[*k,v] for k,v in sorted(by.items())]

def cases(rows):
    former={r[0] for r in rows if r[20] is not None}
    later={r[0] for r in rows if r[14] is not None}
    allsolo={r[0] for r in rows if r[11]==r[12]==1}
    assert (len(former),len(later),len(former&later))==(604,600,598)
    assert former|later==allsolo
    assert all(r[1]=='no_xml' and r[6] is None and (r[7] is None or r[0]==78919599) for r in rows if r[0] in allsolo)
    return former,later,allsolo

def local_checks(rows,evidence,allsolo,former,later):
    c=duckdb.connect(config={'threads':2,'memory_limit':'1500MB','temp_directory':'',
                            'preserve_insertion_order':False})
    def sql(q):return c.execute(q).fetchall()
    def one(q):return sql(q)[0]
    local_pins={}
    def checked(path,h):
        assert sha(path)==h
        local_pins[path.relative_to(D).as_posix()]=h
        return path.as_posix()
    jan,feb,mar=[checked(P/'events'/(m+'.parquet'),
         read(P/'logs'/f'gpu04_events_{m}.json')['hashes'][f'phase2_20261225/partitions/events/{m}.parquet'])
         for m in ('2025-01','2025-02','2025-03')]
    logs=checked(P/'moves27/log.jsonl.gz',report('moves27')['sha256'])
    raw=checked(P/'identity/january_create.tsv.gz',report('january_create')['sha256'])
    c.execute("""create temp table cohort(page_id bigint,grp varchar,ts timestamp,ns int,jan_rev bigint,
        log_id bigint,peer_id bigint,expected_kind varchar,archived boolean,prior_first timestamp,prior_seen timestamp)""")
    samples=[]
    for r in rows:
        pid=r[0]
        if pid not in allsolo:continue
        group='both' if pid in former&later else 'early_only' if pid in former else 'later_only'
        samples.append([pid,group,r[9],r[8],r[7],r[15] or r[18] or r[19],r[14] or r[17],
                        r[16] or r[20].split('_')[0],pid in evidence,r[22],r[23]])
    c.executemany("insert into cohort values (?,?,?,?,?,?,?,?,?,?,?)",samples)
    c.execute(f"""create temp table relevant as select source_row,page_id,ns,ts,title,action,created
        from '{jan}' where entity='page' and (page_id in (from cohort select page_id)
            or page_id in (from cohort select peer_id));
        create temp table births as select c.*,e.source_row,e.title,e.created
        from cohort c join relevant e using(page_id,ts,ns) where e.action='create';
        create temp table operations as select log_id,at_utc::timestamp t,kind,op,src,dst,no_redirect,associated
        from read_json_auto('{logs}',sample_size=-1) semi join cohort using(log_id);
        create macro full_title(ns,t) as (case ns when 0 then '' when 1 then 'Talk:' when 2 then 'User:'
            when 3 then 'User_talk:' when 4 then 'Wikipedia:' when 5 then 'Wikipedia_talk:' when 6 then 'File:'
            when 7 then 'File_talk:' when 10 then 'Template:' when 11 then 'Template_talk:' when 14 then 'Category:'
            when 15 then 'Category_talk:' when 100 then 'Portal:' when 118 then 'Draft:' when 119 then 'Draft_talk:'
            when 12 then 'Help:' when 13 then 'Help_talk:' when 101 then 'Portal_talk:' when 828 then 'Module:'
            when 829 then 'Module_talk:' end)||t;
        create temp table linked as select b.*,l.kind,l.op,l.no_redirect,l.associated,
        l.src=full_title(b.ns,b.title) as birth_source,
        e.ns=b.ns and e.title=b.title as peer_source, l.dst=full_title(e.ns,e.title) as peer_dest
        from births b join operations l on b.log_id=l.log_id and b.ts=l.t and b.expected_kind=l.kind
        join relevant e on e.page_id=b.peer_id and e.ts=b.ts and e.action=l.kind
        where b.page_id<>b.peer_id and (l.src=full_title(e.ns,e.title)
               or (l.kind='move' and l.dst=full_title(e.ns,e.title)))""")
    assert one("select count(*),count(distinct page_id),count(distinct log_id),countif(birth_source) from linked")== (606,)*4
    before=dict(columns=['cohort','operation','no_redirect','pages','main','jan_revision','peer_src','peer_dest','processed'],
                same_second=sql("""select grp,kind,no_redirect,count(*),countif(ns=0),count(jan_rev),
                coalesce(countif(peer_source),0),coalesce(countif(peer_dest),0),countif(archived)
                from linked group by 1,2,3 order by 1,2,3"""),
                peers=one("""select count(distinct peer_id),countif(peer_id<page_id),
                  countif(peer_id in (from cohort select page_id)) from linked"""),
                exception_ids=sql("""select page_id,grp,ns,jan_rev,peer_id,log_id,kind,no_redirect,associated,
                    archived from linked where grp<>'both' order by page_id"""),
                proof=fingerprint(sql('select * from linked order by page_id')))
    # Separate retrospective paths. Export time is later than the admission cutoff.
    roster=report('roster_verified')
    assert roster['complete']
    folder=P/'roster'/read(P/'roster/verified_directory.json')['directory']
    paths=[checked(folder/k,h) for k,h in roster['parts'].items()]
    c.execute(f"""create view roster as from read_parquet({paths!r});
        create temp table post as select page_id,ts,rev,parent,nbytes,content_hash,ns,title
        from read_parquet({[feb,mar]!r}) semi join cohort using(page_id)
        where ts>='2025-02-01' and ts<'2025-03-08' and entity='revision';
        create temp table firsts as select *,count(*) over(partition by page_id,ts) ties
        from post qualify rank() over(partition by page_id order by ts)=1;
        create temp table pre_raw as from read_csv('{raw}',delim='\\t',header=false,quote='',
            columns={{'source_row':'bigint','page_id':'bigint','ts':'timestamp','rebuilt':'boolean',
                     'created':'timestamp','first_edit':'timestamp'}});
        create temp table retrospective as select l.page_id,l.grp,l.ns,l.archived,l.relation,
            l.kind,l.prior_first,l.prior_seen,l.jan_rev,
            a.first_edit,a.rebuilt,l.created is not distinct from a.created as clock_check,
            j.rev as feb_rev,j.is_redirect as feb_redirect,j.ns as feb_ns,j.title=l.title as feb_title,
            other.rev as peer_feb_rev,other.is_redirect as peer_redirect,
            e.ts as event_time,e.rev as event_rev,e.parent,e.nbytes,e.content_hash,e.ties,e.ns=l.ns and e.title=l.title same_name
        from (select *,if(ns=0,'main','other') relation from linked) l
        join pre_raw a using(source_row,page_id,ts)
        left join (from roster semi join cohort using(page_id)) j on l.page_id=j.page_id
        left join (from roster where page_id in (from cohort select peer_id)) other on other.page_id=l.peer_id
        left join firsts e on l.page_id=e.page_id""")
    export=one("select count(*),max(page_id) from roster")
    assert export[0]==roster['rows']
    assert one("""select count(*),count(distinct page_id),countif(clock_check),
      countif(grp<>'later_only' and (prior_first is distinct from first_edit or prior_seen is distinct from event_time))
      from retrospective""")== (606,606,606,0)
    c.execute("""create temp table indexed(page_id bigint,xrev bigint,xts timestamp,xparent bigint,
                                           xbytes bigint,xstatus varchar,xdigest varchar)""")
    versions=[(p,*v) for p,events in evidence.items() for v in events]
    if versions:c.executemany('insert into indexed values (?,?,?,?,?,?,?)',versions)
    c.execute("""create temp table comparison as select a.*,z.* exclude(page_id),z.xts is not null as visible_xml,
        a.event_rev=z.xrev and a.event_time=z.xts and coalesce(a.parent,0)=coalesce(z.xparent,0) as same_event,
        a.nbytes=z.xbytes and a.content_hash=z.xdigest and z.xstatus='ok' as text_meta,
        case when event_time is not null and coalesce(parent,0)=0 and first_edit=event_time then 'observed_root'
        when event_time is not null and coalesce(parent,0)=0 and first_edit is null then 'observed_root_no_field'
        when event_time is null and first_edit>='2025-03-08' then 'field_after_window'
        when event_time is null and first_edit is null then 'no_field_no_revision'
        else 'other' end as time_group from retrospective a left join
        (select *,count(*) over(partition by page_id,xts) xties from indexed
         qualify rank() over(partition by page_id order by xts)=1) z using(page_id)""")
    assert one("select count(*),count(distinct page_id) from comparison")== (606,606)
    late=dict(export_footer=roster['dump_footer'],export_max_id=export[1],
        columns=['group','timing','pages','above_export_max','same_id_feb','main','peer_feb','processed',
                 'xml_present','event_matches_xml','same_and_digest','event_title_and_ns_match'],
        by_group=sql(f"""select grp,time_group,count(*),countif(page_id>{export[1]}),count(feb_rev),
            countif(ns=0),count(peer_feb_rev),countif(archived),countif(visible_xml),coalesce(countif(same_event),0),
            coalesce(countif(same_event and text_meta),0),coalesce(countif(same_name),0)
            from comparison group by all order by 1,2"""),
        exceptions=sql("""select page_id,jan_rev,feb_rev,feb_ns,feb_redirect,feb_title,peer_feb_rev,peer_redirect,
          time_group,event_rev,xrev,xstatus from comparison where grp<>'both' or feb_rev is not null
          or (archived and (event_time is not null or visible_xml) and not coalesce(same_event and text_meta,false))
          order by page_id"""),
        checked_revisions=len(versions),
        proof=fingerprint(sql("select * from comparison order by page_id")))
    c.close()
    return local_pins,before,late

def run(n):
    pins,records,entrants=collect(n)
    former,later,solo=cases(records)
    base=routes(732,records)
    selected=routes(n,records)
    print('cohort',len(records),len(solo),'by route',Counter(selected[i][0] for i in solo),flush=True)
    evidence,proof=xml_probe(sorted(solo),selected)
    print('index receipts',len(proof),'found',sum(bool(x) for x in evidence.values()),flush=True)
    lp,before,late=local_checks(records,evidence,solo,former,later)
    result=dict(frozen=732,comparison=n,freeze_count=1809,entrants=entrants,
        retained=sum(r[3]=='unresolved' for r in records),historical_289_months=289,
        categories=['opening_xml_732','route_at_comparison','history_prior_to_cutoff',
                    'current_status','current_xml_if_unresolved','count'],
        baseline=summary(records,base) if n==732 else None,current=summary(records,selected),
        cohort_counts=dict(early=len(former),later=len(later),shared=len(former&later),union=len(solo)),
        before=before,retrospective_only=late,post_used_for_selection=False,
        changed_membership=False,sample_drawn=False,draw_allowed=False,cohort_sha256=fingerprint([r[0] for r in records]),
        input_rows_sha256=fingerprint(records),source_tables=pins,
        xml_index_probes_sha256=fingerprint(evidence),index_pins=proof,local_pins=lp,
        archive_inventory_sha256=sha(R/'annual_archive_routes.csv'),catalog_sha256=sha(R/f'catalog_xml{n}_months18.json'),
        receipt_sha256=sha(R/f'review_status{n}.json'),script_sha256=sha(Path(__file__)))
    if n>732:
        d=report('dispute_trace732')
        assert result['cohort_sha256']==d['cohort_sha256']
        result['baseline_receipt']=sha(R/'dispute_trace732.json')
    print(json.dumps([before,late],ensure_ascii=False,default=str,indent=1))
    target=R/f'dispute_trace{n}.json'
    data=json.dumps(result,ensure_ascii=False,indent=2,default=str)+'\n'
    if target.exists():assert read(target)==json.loads(data)
    else:
        with target.open('x',encoding='utf-8',newline='\n') as stream:stream.write(data)

if __name__=='__main__':run(int(sys.argv[1]) if len(sys.argv)>1 else 732)


