"""Read signed local evidence only. Materialize the opening delta, not a new sample.

Use --check for a dry run on currently signed inputs. No connection or upload is made.
The final projection is written once, after all split reviews close.
"""
from collections import Counter,defaultdict
from pathlib import Path
import argparse
import gzip
import json
import uuid
from base import D,P,R,sha
import duckdb
from revision_ledger import _digest,_binding
from tail_stage import HOME,verify_saved
from tail_review import groups,targets
from tail_routes import load,NEEDS,write_once
from tail_legacy import local as verify_legacy,DEST as LEGACY

if not __debug__:
    raise RuntimeError('requires assertions')

OUT=R/'tail_projection3108.json'
ROOT=NEEDS.parent/'projection'
LEDGER=P/'expansion/revision_ledger_v1'
ROUTES=R/'tail_routes3108.json'
PLAN=R/'tail_placement3108.json'
REVIEW=R/'tail_review3108.json'
OLD=R/'tail_legacy3108.json'
CATALOG=R/'catalog_xml3108_months18.json'
BASELINE=R/'xml3108_months18.json'
TIES=R/'ties3108_sources.json'
SOURCES=R/'tail_stage_progress.json'
DIAG=R/'tail_diagnosis4848272.json'
P06=P/'expansion/p06.tsv.gz'
HEAD='9231fc6bbc68a46510f3fc72eb1526f9c96bb5d8974472bb01c3ecee4a41f16f'


def open_db():
    c=duckdb.connect(config={'threads':2,'memory_limit':'1320MB','temp_directory':''})
    c.execute('set enable_progress_bar=false; set preserve_insertion_order=false')
    return c


def relation(c,query,args=()):
    return c.execute(query,args).fetchall()


def zero(c,query,args=()):
    unexpected=c.execute(query,args).fetchone()
    if unexpected is not None:
        raise ValueError('Unexpected row for '+query[:90]+': '+str(unexpected)[:130])


def inputs(strict):
    assert sha(ROUTES)=='d6f242f66b062040af57a4bb451c2f8f715b127e0f990313bcea76c0de5909a0'
    assert sha(OLD)=='85e80a49b314fa65377049d98885a610c55f69f75f88eb0392c2c0f8c3275288'
    routes,old,plan,review=map(load,(ROUTES,OLD,PLAN,REVIEW))
    for report in (routes,old):
        assert not report['integrated'] and not report['draw_allowed']
        assert all(sha(D/name)==h for name,h in report['pins'].items())
    assert sha(PLAN)==review['pins']['placement']
    for files in [plan['code'],plan['control'],review['pins']['code']]:
        assert all(sha(D/name)==h for name,h in files.items())
    assert not review['integrated'] and not review['draw_allowed']
    jobs={r['job']:r for r in plan['items']}
    assert len(jobs)==339 and set(review['proofs'])<=jobs.keys()
    assert review['verified']==len(review['proofs'])
    if strict:
        stage=load(SOURCES)
        assert review['finished'] and review['verified']==339 and review['split_count']==61
        assert stage['verified']==339 and not stage['running'] and not stage['waiting'] and not stage['failures']
        assert stage['placement_sha256']==sha(PLAN) and set(stage['completed'])==set(jobs)
    cat=load(CATALOG)
    legacy=[a for a in cat['routes'] if a['storage']=='sqlite+zlib']
    assert {r['file'] for r in legacy}=={r['file'] for r in old['per_file']}
    assert len(legacy)==2 and all(r['host']=='gpu05' for r in legacy)
    ack=load(P/'logs/gpu05_legacy.json')
    for r in legacy:
        assert ack['manifest'] in r['manifests']
        assert r['source_sha256']==ack['hashes']['phase2_20261225/legacy/'+r['file']]
    return review,old,jobs,legacy


def prior_ledger(c):
    """Match every old opening revision, including the 3,914 nonrepresentative ties."""
    sources=load(TIES)['sources']
    assert len(sources)==3108
    entries=[]
    for expected,(i,h,opening,n) in enumerate(sources,1):
        assert i==expected
        job=f'p{i:02}'
        r=load(P/'expansion'/(job+'.proof'))
        assert r['job']==job and r['sha256']==h and r['counts']['opening_rows']==n
        entries.append(dict(r,_opening_sha256=opening))
    previous=load(BASELINE)
    assert previous['counts']['opening_rows']==60064336 and previous['opening_ids']==60060422
    binding=_binding(entries,load(CATALOG),previous)
    remaining=previous['counts']['opening_rows']
    parts={}
    parent=HEAD
    end=3108
    while parent:
        assert end>0
        folder=LEDGER/str(end)
        record=load(folder/'ledger.json')
        assert record.pop('sha256')==parent==_digest(record)
        assert record['version']==1 and record['end']==end and record['total_rows']==remaining
        if end==3108: assert binding==record['binding']
        path=folder/'all_opening_ids.parquet'
        assert sha(path)==record['parquet_sha256']
        parts[path.as_posix()]=record['part_rows']
        remaining-=record['part_rows']
        parent=record['parent']
        end-=24
    assert len(parts)==101 and remaining==0
    assert dict(relation(c,'select filename,count(rev) from read_parquet(?,filename=true) group by 1',[list(parts)]))==parts
    # Only the new side belongs in memory. Do not build a hash table on the 60 M prior rows.
    c.execute("set disabled_optimizers='build_side_probe_side'")
    try:
        for i in range(3):
            zero(c,f'''select rev from read_parquet(?) semi join
                    (select rev from raw where hash(rev)%3={i}) incoming using(rev) limit 1''',[list(parts)])
    finally:
        c.execute("reset disabled_optimizers")
    return dict(head=HEAD,binding=binding,parts=len(parts),rows=sum(parts.values()),conflicts=0)


def register(c,review,old,jobs,legacy):
    """Check per-file signatures first, independent of the publication queue."""
    totals=Counter()
    meta=[]
    pins={}
    for job,proof in review['proofs'].items():
        r=jobs[job]
        assert sha(HOME/(job+'.proof'))==proof
        rec=verify_saved(r)
        counts=rec['counts']
        totals.update(counts)
        n=counts.get('opening_rows',0)
        assert counts['pages']>=counts.get('pre_cutoff_pages',0)
        if r['kind']=='revision_piece': assert counts['pages']==1
        path=HOME/(job+'.tsv.gz')
        meta.append([job,r['file'],r['host'],r['kind'],r['lo'],r['hi'],path.as_posix(),n])
        pins[job]=dict(source_file=r['file'],host=r['host'],source_sha256=r['sha256'],proof=proof,
                       opening_sha256=sha(path),opening_rows=n,archive_revisions=counts['total'])
    if review['finished']: assert totals==load(SOURCES)['counts']
    pages=verify_legacy()
    assert len(pages)==old['opening_pages'] and sum(map(len,pages.values()))==old['opening_rows']
    for i,r in enumerate(legacy):
        job=f'legacy_{i}'
        bounds=[p for p in pages if r['lo']<=p<=r['hi']]
        n=sum(len(pages[p]) for p in bounds)
        assert len(bounds)==next(x['opening_pages'] for x in old['per_file'] if x['file']==r['file'])
        meta.append([job,r['file'],r['host'],'legacy',r['lo'],r['hi'],LEGACY.as_posix(),n])
        pins[job]=dict(source_file=r['file'],host=r['host'],source_sha256=r['source_sha256'],
                       opening_sha256=sha(LEGACY),opening_rows=n)
    assert sum(r[-1] for r in meta)==totals['opening_rows']+old['opening_rows']
    c.execute('''create table sources(source_job varchar,source_file varchar,host varchar,
                 raw_scope varchar,lo bigint,hi bigint,filename varchar,expected bigint)''')
    c.executemany('insert into sources values (?,?,?,?,?,?,?,?)',meta)
    files=sorted({r[6] for r in meta if r[7]})
    c.execute("""create table raw as
        select page_id,rev,ts,parent,nbytes,quality,digest,kind,source_job,source_file,host,raw_scope
        from read_csv(?,header=false,delim='\t',filename=true,quote='',compression='gzip',
             columns={'page_id':'bigint','rev':'bigint','ts':'timestamp','parent':'bigint',
                      'nbytes':'bigint','quality':'varchar','digest':'varchar','kind':'varchar'},
             auto_detect=false) r join sources s on s.filename=r.filename and r.page_id between s.lo and s.hi
    """,[files])
    zero(c,'''select source_job,expected,count(page_id) from sources left join raw using(source_job)
              group by all having expected<>count(page_id)''')
    zero(c,'''select rev from raw where ts is null or ts>='2025-02-01' or parent is null or parent<0
              or page_id<=0 or rev is null or rev<=0 or kind is null or quality is null
              or quality not in ('ok','empty','inconsistent','missing')
              or (quality in ('ok','empty')) is distinct from (digest is not null)
              or (quality='ok' and coalesce(nbytes,0)<=0) or (quality='empty' and nbytes is distinct from 0)''')
    zero(c,'select source_job,page_id from raw group by all having min(ts)<>max(ts)')
    zero(c,'select rev from raw group by 1 having count(*)<>1')
    return pins,totals


def split_pages(c,review,jobs):
    """Filter p06 to exactly its shared page. Compare TSV winners to whole-chain audits."""
    with gzip.open(P06,'rt',encoding='ascii') as src:
        lines=src.readlines()
    assert len(lines)==load(P/'expansion/p06.proof')['counts']['opening_rows']==9887
    assert not any(row.startswith('4848272\t') for row in lines)
    groups_by_page={p:(host,j) for p,host,j in groups(list(jobs.values()))}
    # Never publish an interim winner for a page whose pieces are not all signed.
    c.execute('create table split(page_id bigint,history_state varchar,history_flags varchar)')
    allraw=defaultdict(list)
    for row in relation(c,"""select page_id,source_job,rev,ts::varchar,parent,nbytes,quality,digest,kind
                       from raw where page_id in (select unnest(?)) order by page_id,rev""",[list(groups_by_page)]):
        allraw[row[0]].append(row[1:])
    findings={}
    for page,(host,keys) in sorted(groups_by_page.items()):
        meta=review['split'].get(str(page))
        if not meta:
            c.execute("insert into split values (?,'pending','')",[page])
            continue
        path=R/'tail_split3108'/(str(page)+'.json')
        assert sha(path)==meta['sha256']
        x=load(path)
        assert x['host']==host and x['page']==page and not x['integrated'] and not x['missing_local_proofs']
        assert x['opening_exclusive']=='2025-02-01' and x['stop_exclusive']=='2025-03-08'
        assert x['main']==keys[0] and [s['job'] for s in x['sources']]==keys
        assert x['status']==meta['status']==('blocked' if x['reasons'] else 'verified')
        assert x['reasons']==meta['reasons'] and not x['foreign_count']
        assert x['input_rows']==x['unique_revisions']==sum(s['rows'] for s in x['sources'])
        assert x['input_rows']==sum(x['statuses'].values())
        assert not x['counts']['duplicate_revision'] and not x['counts']['conflicting_revision']
        rows=allraw[page]
        for s in x['sources']:
            job=s['job']
            assert job=='p06' or job in review['proofs']
            p=(P/'expansion' if job=='p06' else HOME)/(job+'.proof')
            rec=load(p)
            ref=rec.get('spec',rec)
            assert s['sha256']==ref['sha256'] and s['file']==ref['file'] and ref['host']==host
            assert s['manifest']==rec['receipt'] and rec['proof_sha256']==s['manifest_sha256']
            assert s['hashes']['opening.tsv.gz']==sha(p.with_suffix('.tsv.gz'))
            assert s['opening_revs']==[r[1] for r in rows if r[0]==job]
            if job!=keys[0]:
                assert s['rows']==rec['counts']['total']-rec['counts'].get('future',0)
        latest=max((r[2] for r in rows),default=None)
        winners=[dict(jobs=[job],rev=rev,ts=ts,parent=parent,size=n,status=q,digest=h,kind=k)
                 for job,rev,ts,parent,n,q,h,k in rows if ts==latest]
        assert winners==x['opening'] and x['opening_tied']==(len(winners)>1)
        assert not x['existing_opening_changed'] or keys[0]!='p06'
        if page==4848272:
            diag=load(DIAG)
            assert diag['join_sha256']==sha(path) and not x['main_opening'] and x['adds_opening']
            assert [r['rev'] for r in winners]==[1273142803] and x['counts']['unreadable_body']==88
        state='split_history_flagged' if x['reasons'] else 'split_history_checked'
        c.execute('insert into split values (?,?,?)',[page,state,'|'.join(x['reasons'])])
        findings[str(page)]=dict(sha256=meta['sha256'],history_state=state,flags=x['reasons'],
                   raw_rows=len(rows),retained=len(winners),selected_jobs=[w['jobs'][0] for w in winners],
                   opening_tied=x['opening_tied'],chain_revisions=x['unique_revisions'])
    assert len(findings)==review['split_count']
    return findings


def project(c):
    # The minimum rev only marks the old schema's representative, never a tie resolution.
    c.execute("""create table opening as
      with last_second as (
        select page_id,max(ts) ts from raw group by page_id
      ), heads as (
        select page_id,ts,count(*) ties,min(rev) rep from raw
        join last_second using(page_id,ts) group by page_id,ts
      ), marked as (
        select r.*,h.ties,h.rep,s.history_state,s.history_flags from raw r
        join heads h using(page_id,ts) left join split s using(page_id)
        where s.history_state is distinct from 'pending'
      )
      select page_id,rev,ts,parent,nbytes,quality,digest,kind,ties,source_job,source_file,host,
             if(history_state is null,raw_scope,'split_page') as scope,
             coalesce(history_state,'not_checked') history_state,coalesce(history_flags,'') history_flags,
             case when ties>1 then 'time_tie' when quality<>'ok' or digest is null then 'unreadable'
                  when kind in ('direct','qualified') then 'redirect' when kind='no_directive' then 'readable_no_directive'
                  else 'uncertain_directive' end opening_state,
             rev=rep is_representative
        from marked""")
    zero(c,'''select page_id from opening group by 1 having count(distinct rev)<>count(*) or min(ts)<>max(ts)
       or min(ties)<>count(*) or max(ties)<>count(*) or countif(is_representative)<>1
       or min(rev)<>min(rev) filter(where is_representative)''')
    zero(c,'''with expected as (select page_id,rev from raw
           anti join (select page_id from split where history_state='pending') waiting using(page_id)
           qualify ts=max(ts) over(partition by page_id))
           select rev from expected full join opening using(page_id,rev)
           where source_job is null or expected.page_id is null''')


def compare(c,review,old,legacy):
    selected,held=targets()
    c.execute("""create table baseline as
       select page_id::bigint page_id,need,candidate_rev::bigint candidate_rev,in_fixed::int in_fixed,
              reason,route_kind,archive_file,cluster_id,is_split_page::int is_split_page,no_xml::int no_xml
       from read_csv(?,header=true,all_varchar=true)""",[NEEDS.as_posix()])
    expected=dict(relation(c,"select page_id,candidate_rev from baseline where need='pending' and no_xml=1"))
    assert selected==expected and held=={p for p, in relation(c,"select page_id from baseline where need='review'")}
    assert relation(c,'select count(*),count(distinct page_id) from baseline')==[(199181,199181)]
    c.execute("""create table review as with scoped as (
      select b.*,s.source_job as main_job,case when b.is_split_page=1 then 'split_page'
                  else coalesce(s.raw_scope,'not_targeted') end as scope,
             if(b.is_split_page=1,sp.history_state<>'pending',s.source_job is not null) as in_projection_range
      from baseline b left join (from sources where raw_scope<>'revision_piece') s
           on b.archive_file=s.source_file left join split sp using(page_id))
      select b.*,o.rev,o.ts,o.parent,o.nbytes,o.quality,o.digest,o.kind,o.ties,o.source_job,
          o.opening_state,o.history_state,o.history_flags,
          case when not b.in_projection_range then 'not_targeted'
               when o.page_id is null then 'absent'
               when b.need='review' then 'review_evidence'
               when o.ties>1 then 'time_tie'
               when o.rev<>b.candidate_rev then 'different_revision'
               when o.opening_state='readable_no_directive' then 'same_revision_readable_no_directive'
               else o.opening_state end as comparison
      from scoped b left join (select * from opening where is_representative) o using(page_id)""")
    assert relation(c,'select count(*),count(distinct page_id) from review')==[(199181,199181)]
    zero(c,"select page_id from review where rev is not null and (not in_projection_range or no_xml<>1)")
    baseline={r['file']:r for r in old['per_file']}
    expected={job:(entry['outcomes'],entry['review_in_range']) for job,entry in review['main'].items()}
    expected.update({f'legacy_{i}':(baseline[r['file']]['pending_outcomes'],baseline[r['file']]['review_in_range'])
                     for i,r in enumerate(legacy)})
    byjob=defaultdict(Counter)
    held_counts=Counter()
    for job,need,state,n in relation(c,"""select main_job,need,comparison,count(*) from review
                   where in_projection_range and scope<>'split_page' group by all"""):
        if need=='pending': byjob[job][state]+=n
        else: held_counts[job]+=n
    for job,(counts,held_count) in expected.items():
        assert dict(byjob[job])==counts and held_count==held_counts[job],job
    assert dict(relation(c,"""select page_id,comparison from review where in_projection_range
                       and scope='split_page' and need='pending'"""))=={
                       int(p):v['opening'] for p,v in review['split'].items() if v['candidate']}
    assert {p for p, in relation(c,"""select page_id from review where in_projection_range
                       and scope='split_page' and need='review'""")}=={
                       int(p) for p,v in review['split'].items() if v['in_review']}
    assert relation(c,"""select count(*) from review where need='pending' and in_projection_range""")==[
                         (review['candidates_compared']+old['pending'],)]
    if review['finished']:
        assert relation(c,"""select need,count(*) from review where in_projection_range group by 1 order by 1""")==[
                        ('pending',161865),('review',12)]
    return {key:dict(relation(c,"select comparison,count(*) from review where need=? group by 1",[key]))
            for key in ['pending','review']}


def check_parquet(c,name,path):
    schema=relation(c,f'describe {name}')
    assert relation(c,'describe select * from read_parquet(?)',[path.as_posix()])==schema
    for i in range(4):
        for a,b in ((name,'read_parquet(?)'),('read_parquet(?)',name)):
            zero(c,f'''select * from {a} where hash(page_id)%4={i}
                     except all select * from {b} where hash(page_id)%4={i} limit 1''',[path.as_posix()])
    return dict(path=path.relative_to(D).as_posix(),bytes=path.stat().st_size,
                rows=relation(c,f'select count(*) from {name}')[0][0],sha256=sha(path),
                schema=[[row[0],row[1]] for row in schema])


def export(c,name):
    assert name in ('opening','review')
    ROOT.mkdir(exist_ok=True)
    dest=ROOT/(name+'.parquet')
    if dest.exists():return check_parquet(c,name,dest)
    temp=ROOT/(name+'.'+uuid.uuid4().hex+'.inprogress')
    c.execute(f'copy (select * from {name} order by page_id,rev) to ? (format parquet,compression zstd)',
              [temp.as_posix()])
    stats=check_parquet(c,name,temp)
    # Windows rename refuses replacement if a concurrent writer has already published.
    temp.rename(dest)
    assert sha(dest)==stats['sha256']
    return dict(stats,path=dest.relative_to(D).as_posix())


def build(dry=False):
    review,old,jobs,legacy=inputs(not dry)
    print('Signed inputs',review['verified'],'split audits',review['split_count'],flush=True)
    with open_db() as c:
        manifests,counts=register(c,review,old,jobs,legacy)
        ledger=prior_ledger(c)
        split=split_pages(c,review,jobs)
        project(c)
        c.execute('drop table raw')
        comparisons=compare(c,review,old,legacy)
        print('Reconciled opening heads',comparisons,flush=True)
        raw=sum(r['opening_rows'] for r in manifests.values())
        retained=dict(relation(c,'select source_job,count(*) from opening group by 1'))
        for job,rec in manifests.items():
            rec['retained_rows']=retained.get(job,0)
            assert 0<=rec['retained_rows']<=rec['opening_rows']
        rows,pages,tied,multiplicity,rep=relation(c,"""select count(*),count(distinct page_id),
          countif(is_representative and ties>1),max(ties),countif(is_representative) from opening""")[0]
        assert rows==sum(retained.values()) and rep==pages
        if review['finished']:
            assert raw-rows==sum(x['raw_rows']-x['retained'] for x in split.values())
            assert len(manifests)==341 and len(split)==61
        report=dict(checkpoint=3108,tail_archives=review['verified'],legacy_archives=2,tail_counts=counts,
                 raw_rows=raw,opening_rows=rows,opening_pages=pages,nonrepresentative_rows=rows-pages,
                 tied_pages=tied,max_ties=multiplicity,superseded_or_deferred=raw-rows,
                 comparisons=comparisons,prior_ledger=ledger,split_count=len(split),
                 by_scope={scope:dict(rows=n,pages=p,tied_pages=t) for scope,n,p,t in relation(c,
                 'select scope,count(*),count(distinct page_id),countif(is_representative and ties>1) from opening group by 1')},
                 history_states=dict(relation(c,"select history_state,count(*) from opening where is_representative group by 1")),
                 split_flags=Counter(k for x in split.values() for k in x['flags']),
                 flagged_candidates=relation(c,"""select count(*) from review where need='pending'
                              and history_state='split_history_flagged'""")[0][0],
                 opening_exclusive_utc='2025-02-01 00:00:00',projection_only=True,
                 integrated=False,draw_allowed=False,sample_drawn=False,membership_changed=False,
                 limits=['One representative per page matches min(rev) only for compatibility. All ties retained.',
                         'Revision collision checks cover local opening exports and the prior opening ledger.',
                         'Split chain diagnostics include later history and do not determine opening eligibility.',
                         'A readable matching revision does not certify event time, length, identity or full history.'])
        if dry:return report
        assert load(REVIEW)==review
        report.update(sources=manifests,split_pages=split,duckdb=duckdb.__version__,
                      pins={p.relative_to(D).as_posix():sha(p) for p in (
                          ROUTES,PLAN,REVIEW,OLD,CATALOG,BASELINE,TIES,SOURCES,DIAG,LEGACY,P06,NEEDS,
                          D/'tail_projection.py',D/'revision_ledger.py',P/'expansion/p06.proof',P/'expansion/p06.done')})
        report['files']={name:export(c,name) for name in ('opening','review')}
        write_once(OUT,(json.dumps(report,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode())
        return report


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true',help='read and validate available signed inputs only')
    result=build(parser.parse_args().check)
    print(json.dumps({k:v for k,v in result.items() if k not in ('sources','split_pages','pins')},indent=2))
