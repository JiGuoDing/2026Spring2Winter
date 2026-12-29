"""Append-only GPU04 CPU merger. Runs inside a low-priority SSH worker with a binary stdin."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import time
import uuid
import zlib

if not __debug__:
    raise RuntimeError("assertions required")

ROOT=Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bound_file(path,expected):
    assert path.resolve()==path and path.is_file()
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=expected:
            raise ValueError('file changed: '+path.name)


def validate_window(end,shadow):
    if type(end) is not int or type(shadow) is not bool or not (
        (shadow and end==1428) or (not shadow and end in range(1932,2485,24))
    ):
        raise ValueError('unreserved batch')


def read_packet(stream,length,expected):
    assert 0<=length<=256*10**6
    value=stream.read(length)
    if len(value)!=length or digest(value)!=expected:
        raise ValueError('packet not verified')
    return value


def load_inputs(stream,spec):
    end=spec['end']
    validate_window(end,spec['shadow'])
    packets=[]
    assert len(spec['inputs'])==24
    spans=[]
    for i,(job,lo,hi,count,size,h) in enumerate(spec['inputs'],end-23):
        assert job==f'p{i}' and type(lo) is int and type(hi) is int and 0<lo<=hi
        assert type(count) is int and count>=0
        spans.append((lo,hi))
        packets.append(read_packet(stream,size,h))
    spans.sort()
    assert all(a[1]<b[0] for a,b in zip(spans,spans[1:]))
    compressed=read_packet(stream,*spec['ties'])
    assert not stream.read(1)
    raw=zlib.decompress(compressed)
    assert digest(raw)==spec['ties_raw']
    tied=json.loads(raw)
    assert len(tied)==spec['ties_count']
    return packets,tied


def materialize(db,spec,packets,tied):
    """Read all raw revisions including nonrepresentatives of equal-time ties."""
    def row(sql):return db.execute(sql).fetchone()
    db.execute("""create temp table incoming(pid bigint,rev bigint,ts timestamp,parent bigint,
        nbytes bigint,quality varchar,digest varchar,kind varchar)""")
    for entry,data in zip(spec['inputs'],packets,strict=True):
        job,lo,hi,total=entry[:4]
        text=gzip.decompress(data).decode('ascii').removesuffix('\n')
        lines=text.split('\n') if text else []
        assert len(lines)==total and all(s.count('\t')==7 for s in lines),job
        if not lines:continue
        db.execute("""insert into incoming
            select a[1],a[2],a[3],a[4],a[5],a[6],nullif(a[7],''),a[8]
            from (select string_split(unnest(string_split(?, '\n')),'\t') a)""",[text])
        assert row(f'select count(*) from incoming where pid between {lo} and {hi}')==(total,),job
    db.execute("create temp table tied(pid bigint,rev bigint)")
    if tied:
        db.execute("insert into tied select unnest(?),unnest(?)",
                   [[int(r[1]) for r in tied],[int(r[2]) for r in tied]])
    assert row("select count(*),sum(ties) from old_snapshot")==tuple(spec['prior_counts'])
    assert row("""select count(*) from (select page_id,rev,ties from old_snapshot where ties>1) b
        full join (select pid,count(*) n,min(rev) head from tied group by pid) t on b.page_id=t.pid
        where (b.rev,b.ties) is distinct from (t.head,t.n)""")== (0,)
    assert row('select count(distinct rev) from tied')==(len(tied),)
    count=sum(r[3] for r in spec['inputs'])
    assert row("""select count(*),count(distinct rev),countif(ts is null or ts>='2025-02-01'),
        countif(pid is null or rev<=0) from incoming""")== (count,count,0,0)
    assert row("select count(*) from (select pid from incoming group by pid having min(ts)<>max(ts))")== (0,)
    assert row("select count(*) from old_snapshot b semi join incoming r on b.page_id=r.pid")== (0,)
    assert row("select count(*) from old_snapshot b semi join incoming r on b.rev=r.rev")== (0,)
    assert row("select count(*) from tied t semi join incoming r on t.rev=r.rev")== (0,)
    db.execute("""create temp table fresh as with selected as (
        select *,count(*) over(partition by pid) as ties from incoming
        qualify row_number() over(partition by pid order by rev)=1)
        select r.pid page_id,r.rev,r.ts,r.parent,r.nbytes,r.quality,r.digest,r.kind,r.ties,f.flag,
        case when f.flag is null then 'no_event' when f.flag<>'candidate' then f.flag
        when r.ties<>1 then 'tied' when r.ts<>f.ts or r.rev<>f.rev then 'revision_conflict'
        when r.quality<>'ok' then 'bad_body' when r.kind='no_directive' then 'three_key_text'
        when r.kind in ('direct','qualified') then r.kind else 'uncertain' end as outcome
        from selected r left join anchor f on f.page_id=r.pid;
        create view expected as select * from old_snapshot union all select * from fresh""")
    added=row('select count(*),count(distinct page_id),coalesce(sum(ties),0),countif(ties>1) from fresh')
    assert added[0]==added[1] and added[2]==count
    return dict(added=added[0],tied_pages=added[3],opening_rows=count+spec['prior_counts'][1],
                opening_ids=added[0]+spec['prior_counts'][0])


def compare(db,reference,total):
    """Null-sensitive full outer comparison in four disjoint buckets; no row-order assumption."""
    schema=db.execute('describe candidate').fetchall()
    assert len(schema)==11 and schema==db.execute(f'describe {reference}').fetchall()
    def fields(alias):return '('+','.join(alias+'.'+col[0] for col in schema[1:])+')'
    partitions=[]
    for bucket in range(4):
        def part(v):return f'(select * from {v} where hash(page_id)%4={bucket})'
        stats=db.execute(f"""select count(*),countif(x.page_id is null),countif(y.page_id is null),
              countif({fields('x')} is distinct from {fields('y')})
              from {part(reference)} x full join {part('candidate')} y using(page_id)""").fetchone()
        if any(stats[1:]):raise ValueError(f'{reference} row mismatch: {stats}')
        partitions.append(list(stats))
    assert sum(row[0] for row in partitions)==total
    return partitions


def recheck(path,ack_name,sha):
    assert Path(ack_name).parent==Path(ROOT.name)
    proof=ROOT.parent/ack_name
    assert proof.resolve()==proof
    assert proof.read_text().splitlines()==[sha+'  '+str(path.relative_to(ROOT.parent))]
    bound_file(path,sha)


def sync_directory(path):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(fd)
    finally:os.close(fd)


def install(candidate,dest,h):
    """An interrupted publication may already have linked the correct inode."""
    assert candidate.resolve()==candidate and dest.resolve()==dest
    bound_file(candidate,h)
    try:
        os.link(candidate,dest)
        sync_directory(dest.parent)
    except FileExistsError:
        if not dest.samefile(candidate):raise


def rebuild(spec,packets,tied,work,binding,start):
    import duckdb
    from node_audit import digest as filehash
    assert duckdb.__version__=='1.4.3'
    end=spec['end']
    previous=ROOT/'population'/f'xml{end-24}_months18.parquet'
    prefix=ROOT/'population'/'prefix_018.parquet'
    recheck(previous,spec['prior_manifest'],spec['prior'])
    bound_file(prefix,spec['anchor'])
    db=duckdb.connect(config={'threads':2,'memory_limit':'10GB','temp_directory':'',
                              'preserve_insertion_order':False})
    db.execute('set enable_progress_bar=false')
    assert db.execute("select current_setting('temp_directory')").fetchone()==('',)
    db.execute(f"create view old_snapshot as from '{previous}'; create view anchor as from '{prefix}'")
    metrics=materialize(db,spec,packets,tied)
    merged=time.monotonic()
    # No existing partial is touched. Only a fully checked inode can be linked into place.
    attempt=work/uuid.uuid4().hex
    attempt.mkdir()
    dest=attempt/'snapshot.parquet'
    db.execute(f"copy expected to '{dest}' (format parquet,compression zstd,row_group_size 32768)")
    with dest.open('rb') as f:os.fsync(f.fileno())
    written=time.monotonic()
    db.execute(f"create view candidate as from '{dest}'")
    assert db.execute("""select count(*),sum(ties),countif(ts is null or ts>='2025-02-01' or ties<1)
        from candidate""").fetchone()==(metrics['opening_ids'],metrics['opening_rows'],0)
    metrics['opening_groups']=dict(db.execute('select outcome,count(*) from candidate group by outcome').fetchall())
    metrics['checked']=compare(db,'expected',metrics['opening_ids'])
    checked=time.monotonic()
    if spec['shadow']:
        control=ROOT/'population'/'xml1428_months18.parquet'
        recheck(control,spec['reference_manifest'],spec['reference'])
        db.execute(f"create view original as from '{control}'")
        metrics['independent']=compare(db,'original',metrics['opening_ids'])
    db.close()
    metrics.update(binding=binding,relative=attempt.name,opening_sha256=filehash(dest),
                   bytes=dest.stat().st_size,duckdb=duckdb.__version__)
    metrics['seconds']=dict(reconstruct=round(merged-start,3),write=round(written-merged,3),
                            verify=round(checked-written,3),reference_and_digest=round(time.monotonic()-checked,3))
    draft=attempt/'verified.json'
    with draft.open('x') as f:
        json.dump(metrics,f,indent=2)
        f.flush()
        os.fsync(f.fileno())
    sync_directory(attempt)
    os.link(draft,work/'verified.json')
    sync_directory(work)
    return metrics


def main():
    import fcntl
    started=time.monotonic()
    assert socket.gethostname().split('.')[0]=='gpu04' and os.nice(0)>=15 and ROOT==Path.cwd()
    spec=json.loads(sys.stdin.buffer.readline())
    bound_file(ROOT/'control'/'node_audit.py',spec['audit_code'])
    sys.path[:0]=['runtime/python313','control']
    from node_audit import preflight,record
    preflight()
    packets,tied=load_inputs(sys.stdin.buffer,spec)
    end=spec['end']
    name=f'xml{end}_months18'
    label='remote_merge_shadow1428' if spec['shadow'] else name+'_evidence'
    work=ROOT/('remote_merge_shadow1428' if spec['shadow'] else 'remote_merge'+str(end))
    dest=(work if spec['shadow'] else ROOT/'population')/(name+'.parquet')
    assert work.resolve()==work and dest.resolve()==dest
    work.mkdir(exist_ok=True)
    binding=digest(json.dumps(spec,sort_keys=True,separators=(',',':')).encode())
    receipt=work/'verified.json'
    lock=work/'writer.lock'
    assert lock.resolve()==lock and receipt.resolve()==receipt
    with lock.open('ab') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX)
        recovered=receipt.exists()
        if recovered:
            info=json.loads(receipt.read_bytes())
            assert info['binding']==binding
        else:
            if dest.exists() or list(ROOT.glob(f'UPLOAD_SHA256_*_{label}.txt')):
                raise FileExistsError('unbound prior output')
            info=rebuild(spec,packets,tied,work,binding,started)
        assert uuid.UUID(info['relative']).hex==info['relative']
        install(work/info['relative']/'snapshot.parquet',dest,info['opening_sha256'])
        proofs=list(ROOT.glob(f'UPLOAD_SHA256_*_{label}.txt'))
        if proofs:
            proof,=proofs
            manifest=str(proof.relative_to(ROOT.parent))
            recheck(dest,manifest,info['opening_sha256'])
            ack=dict(host='gpu04',files=1,manifest=manifest,bytes=dest.stat().st_size,
                     hashes={str(dest.relative_to(ROOT.parent)):info['opening_sha256']})
        else:
            ack=record(label,[dest],'已签收旧快照及新增 24 份期初修订索引',
                       '独立重建并核对原快照，未变更正式工作流' if spec['shadow'] else
                       '增量重建并核对期初全量索引，尚未作为抽样依据')
        assert ack['bytes']==info['bytes'] and list(ack['hashes'].values())==[info['opening_sha256']]
        print(json.dumps(dict(report=info,ack=ack,recovered=recovered,
                             server_seconds=round(time.monotonic()-started,3))))


if __name__=='__main__':
    main()
