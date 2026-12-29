"""Fixed, checksummed coverage checkpoint. Reconcile independent receipts with the opening frame."""
if not __debug__:
    raise RuntimeError("body_checkpoint requires assertions enabled. Disable -O and PYTHONOPTIMIZE.")

import hashlib
from routing import *
from population import S
from collections import Counter
import time
home=P/'expansion'
def verify(i):
    return _verified_opening(i)[0]
def _verified_opening(i):
    job=f'p{i:02}'
    r=load_json(home/(job+'.proof'))
    done=load_json(home/(job+'.done'))
    assert done['summary']==r['counts'] and r['job']==job
    ack=done['ack'];host=r['host']
    assert ack['host']==host and ack['bytes']==r['shard_bytes'] and Path(ack['manifest']).name==r['receipt']
    src=load_json(P/'logs'/(host+'_source_'+job+'.json'))
    assert src['hashes']['phase2_20261225/inputs/'+r['file']]==r['sha256']
    opening_hash=sha(home/(job+'.tsv.gz'))
    if opening_hash!=ack['hashes']['phase2_20261225/shards/'+job+'/opening.tsv.gz']:
        raise AssertionError('changed opening rows: '+job)
    # Reproduce node_audit.record's Unix manifest bytes. This independent
    # proof also covers a stale .done paired with its matching local TSV
    # during the initial full scan or recovery from a missing ledger.
    hashes=ack['hashes']
    manifest=''.join(f'{hashes[path]}  {path}\n' for path in sorted(hashes))
    if hashlib.sha256(manifest.encode('utf8')).hexdigest()!=r.get('proof_sha256'):
        raise AssertionError('changed shard manifest: '+job)
    cnt=r['counts']
    assert cnt['total']==cnt['future']+sum(cnt.get(k,0) for k in ('ok','empty','missing','inconsistent'))
    assert r['lo']<=r['probe']['page']<=r['hi']
    return r,opening_hash
def inventory_now():
    records=[verify(i) for i in range(1,37) if (home/f'p{i:02}.proof').exists()]
    counts=Counter()
    for r in records:counts.update(r['counts'])
    original=load_json(R/'next_archive_progress.json')
    verified={r['job'] for r in records}
    result=dict(utc=now(),verified=len(records),second_batch=len(records)-12,counts=counts,
        original_failures_now_verified=sorted(set(original['failures']) & verified),
        still_failed=sorted(set(original['failures'])-verified),
        no_proof=[f'p{i:02}' for i in range(1,37) if f'p{i:02}' not in verified])
    js(R/'body_receipts.json',result)
    print(result,flush=True)
    return len(records)
def checkpoint(end,n):
    tag=f'xml{end}_months{n}'
    entries=[]
    for i in range(1,end+1):
        entry,opening_hash=_verified_opening(i)
        entries.append(dict(entry,_opening_sha256=opening_hash))
    manifest={r['file']:r for r in rows(R/'annual_archive_routes.csv')}
    old=load_json(R/'shard_catalog.json')
    old['routes']=[r for r in old['routes'] if r['storage']=='sqlite+zlib']
    totals=Counter()
    for r in entries:
        ref=manifest[r['file']];totals.update(r['counts'])
        assert r['sha256']==ref['sha256'] and r['lo']==int(ref['start_page']) and r['hi']==int(ref['end_page'])
        src=load_json(P/'logs'/(r['host']+'_source_'+r['job']+'.json'))
        old['routes'].append(dict(file=r['file'],lo=r['lo'],hi=r['hi'],host=r['host'],
            directory=ROOT+'/shards/'+r['job'],storage='sqlite+zstd',source_sha256=r['sha256'],
            manifests=[src['manifest'],'phase2_20261225/'+r['receipt']]))
    old['routes'].sort(key=lambda x:x['lo'])
    assert all(x['hi']<y['lo'] for x,y in zip(old['routes'],old['routes'][1:]))
    for r in entries:assert locate(old,r['probe']['page'])['file']==r['file']
    merge_projection(end,n,tag,entries,old,totals)

def merge_projection(end,n,tag,entries,old,totals):
    incremental=end>=612 and n==18
    c=db(threads=1,limit='380MB' if incremental else '210MB')
    c.execute("""create temp table xml(page_id bigint,rev bigint,ts timestamp,parent bigint,
      nbytes bigint,quality varchar,digest varchar,kind varchar)""")
    frame=S/f'prefix_{n:03}.parquet'
    prior_sql=''
    previous_ids=0
    ledger=None
    if incremental:
        # All page ranges are disjoint. Do not run a wide window over the full archive.
        prev=f'xml{end-24}_months{n}'
        baseline=S/(prev+'.parquet')
        previous=load_json(R/(prev+'.json'))
        assert previous['archive_count']==end-24 and previous['months']==n
        assert sha(baseline)==previous['opening_sha256']
        assert sha(frame)==load_json(R/'prefix_018.json')['frame_sha256']
        prior_catalog=load_json(R/('catalog_'+prev+'.json'))
        prior_routes=prior_catalog['routes']
        added={r['file'] for r in entries[-24:]}
        assert [r for r in old['routes'] if r['file'] not in added]==prior_routes
        previous_ids=previous['opening_ids']
        prior_sql=f"select * from read_parquet('{baseline.as_posix()}') union all "
        from revision_ledger import enabled,RevisionLedger
        if enabled(home) and all('_opening_sha256' in r for r in entries):
            ledger=RevisionLedger(home,entries,prior_catalog,previous)
        if not (ledger and ledger.parts):
            c.execute("create temp table old_revs(rev bigint)")
    for idx,r in enumerate(entries):
        f=home/(r['job']+'.tsv.gz')
        if incremental and idx<len(entries)-24:
            if ledger and ledger.parts:continue
            c.execute("""insert into old_revs select rev from read_csv(?,header=false,delim='\t',
              quote='',escape='',columns={'pid':'BIGINT','rev':'BIGINT','ts':'TIMESTAMP','parent':'BIGINT',
              'nbytes':'BIGINT','quality':'VARCHAR','digest':'VARCHAR','kind':'VARCHAR'})""",[f.as_posix()])
            continue
        c.execute(f"""copy xml from '{f.as_posix()}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    full="select rev from xml"+(" union all select rev from old_revs" if incremental else "")
    if ledger and ledger.parts:
        ledger.check_new(c,totals['opening_rows'])
        print(now(),'verified all revisions via ledger',totals['opening_rows'],flush=True)
    elif incremental:
        # Equal IDs necessarily map to one bucket. Keep the exact aggregate small.
        assert c.execute(f"select count(*),count(rev) from ({full})").fetchone()==(totals['opening_rows'],)*2
        verified=0
        for bucket in range(32):
            size,unique=c.execute(f"select count(*),count(distinct rev) from ({full}) where hash(rev)%32=?",[bucket]).fetchone()
            assert size==unique
            verified+=size
        assert verified==totals['opening_rows']
        print(now(),'verified all revisions',verified,flush=True)
    else:
        assert c.execute(f"select count(*),count(distinct rev) from ({full})").fetchone()==(totals['opening_rows'],)*2
    new_ids,bad=c.execute("select count(distinct page_id),count(*) filter(ts>='2025-02-01' or ts is null) from xml").fetchone()
    assert bad==0
    if incremental:
        assert c.execute(f"select count(*) from read_parquet('{baseline.as_posix()}') semi join xml using(page_id)").fetchone()==(0,)
        if ledger:ledger.stage(c)
        if not (ledger and ledger.parts):c.execute("drop table old_revs")
        c.execute(f"""create temp table segment as select f.page_id,f.flag,f.rev,f.ts
                   from read_parquet('{frame.as_posix()}') f semi join xml using(page_id)""")
        # Limit each window and wide join to a disjoint subset. The one-row
        # representative is still the lowest revision ID among all tied rows.
        c.execute("""create temp table additions as select *,0::bigint AS ties,
                     null::varchar AS flag,null::varchar AS outcome from xml limit 0""")
        for group in range(8):
            c.execute("""insert into additions with x as (
                select *,count(*) over(partition by page_id) ties from xml where hash(page_id)%8=?
                qualify row_number() over(partition by page_id order by rev)=1)
                select x.*,f.flag,case when f.flag is null then 'no_event'
                    when f.flag<>'candidate' then f.flag when x.ties<>1 then 'tied'
                    when x.ts<>f.ts or x.rev<>f.rev then 'revision_conflict'
                    when quality<>'ok' then 'bad_body' when kind='no_directive' then 'three_key_text'
                    when kind in ('direct','qualified') then kind else 'uncertain' end
                from segment f right join x using(page_id)""",[group])
        assert c.execute("select count(*) from additions").fetchone()==(new_ids,)
        print(now(),'assembled new IDs',new_ids,flush=True)
    path=S/(tag+'.parquet')
    if path.exists():raise FileExistsError(path)
    tmp=path.with_suffix(f'.{os.getpid()}.part')
    if tmp.exists():raise FileExistsError(tmp)
    if incremental:
        c.execute(f"""copy ({prior_sql} select * from additions)
          to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 32768)""")
    else:
        c.execute(f"""copy (with x as (select *,count(*) over(partition by page_id) ties from xml
        qualify row_number() over(partition by page_id order by rev)=1)
        select x.*,f.flag,case when f.flag is null then 'no_event'
            when f.flag<>'candidate' then f.flag when x.ties<>1 then 'tied'
            when x.ts<>f.ts or x.rev<>f.rev then 'revision_conflict'
            when quality<>'ok' then 'bad_body' when kind='no_directive' then 'three_key_text'
            when kind in ('direct','qualified') then kind else 'uncertain' end outcome
         from read_parquet('{frame.as_posix()}') f right join x using(page_id))
         to '{tmp.as_posix()}' (format parquet,compression zstd)""")
    stats=dict(c.execute("select outcome,count(*) from read_parquet(?) group by 1",[tmp.as_posix()]).fetchall())
    assert sum(stats.values())==previous_ids+new_ids
    assert c.execute("select sum(ties),countif(ts>='2025-02-01' or ts is null) from read_parquet(?)",[tmp.as_posix()]).fetchone()==(totals['opening_rows'],0)
    c.close()
    tmp.rename(path)
    report=dict(archive_count=end,legacy_not_in_counts=2,routed=len(old['routes']),counts=totals,
        opening_ids=sum(stats.values()),opening_groups=stats,opening_sha256=sha(path),
        months=n,full_event_check=False,sample_drawn=False)
    js(R/(tag+'.json'),report);js(R/('catalog_'+tag+'.json'),old);print(report,flush=True)
    if ledger:ledger.commit(old,report)
if __name__=='__main__':
    if sys.argv[1:]==['--follow']:
        for _ in range(180):
            if inventory_now()==36:break
            time.sleep(60)
    else:checkpoint(int(sys.argv[1]),int(sys.argv[2]))
