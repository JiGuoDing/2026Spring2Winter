"""Freeze a disjoint 50k candidate set from checkpoint 1524 before reading any daily observations."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'results/scale_sources'
RAW = DEST / 'universe_stream.json.gz'
HOSTROOT = '/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
SEED = 'scale-wiki-candidates-independent-extension-v1|enwiki|20250201|'
LIVE = ROOT / 'results/live_sources'
CHAIN = ROOT / 'results/chain_sources'
CHAIN_HASH = 'a24e68ea8d8ae791bff83f0b025a911fad16be3e68ab71c714a1ebd9e43439b6'
LIVE_HASH = '6fa9c5545717783fda542a307a639404deb95f3ebb702a1f086f1378a5d4a8cc'


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(2**20),b''):
            h.update(b)
    return h.hexdigest()


def inputs():
    def load(filename):
        return json.loads((ROOT/'results'/filename).read_bytes())
    review=load('review_status1524.json')
    frame=load('childguard1524.json')
    assert digest(LIVE/'objects_manifest.json')==LIVE_HASH
    assert digest(CHAIN/'universe_manifest.json')==CHAIN_HASH
    previous=load('chain_sources/universe_manifest.json')
    assert previous['tables']['pages']['sha256']==digest(CHAIN/'universe_pages.parquet')
    earlier=previous['source']['spec']
    prior=load('live_sources/objects_manifest.json')
    assert earlier['candidate_checkpoint']==1428 and earlier['requested']==50000
    assert earlier['prior_ids']==prior['id_list_sha256'] and earlier['live_hash']==LIVE_HASH
    old=prior['source']['spec']
    assert prior['tables']['pages']['sha256']==digest(LIVE/'objects_pages.parquet')
    assert old['requested']==50000 and old['excluded']==[57290653,57354113]
    assert frame['report']['combined_sha256']==review['combined_sha256']
    assert review['continuous']==1524 and not review['sample_drawn']
    signed=load('febdays540.json')['report']['inputs']
    assert len(signed['days'])==41 and signed['days']==old['days']
    assert old['months']=={'2025-01':signed['jan'],'2025-02':signed['feb']}
    return dict(seed=SEED,candidate_checkpoint=1524,candidates=review['rows'],
                frame=review['combined_sha256'],frame_manifest=frame['manifest'],
                excluded=old['excluded'],original=old['original'],months=old['months'],days=old['days'],
                requested=50000,source_code=digest(__file__),live_hash=LIVE_HASH,
                prior={k:old[k] for k in ['seed','frame','frame_manifest','requested']},
                prior_ids=prior['id_list_sha256'],chain_hash=CHAIN_HASH,
                second={k:earlier[k] for k in ['seed','frame','frame_manifest','requested']},
                second_ids=previous['id_list_sha256'])


def remote_run(spec):
    import datetime as dt
    import socket
    sys.path.insert(0,'runtime/python313')
    import duckdb
    assert socket.gethostname().split('.')[0]=='gpu04' and Path.cwd()==Path(HOSTROOT)
    def check(name,checksum,manifest=None):
        assert digest(name)==checksum,name
        if manifest:
            m=Path('..')/manifest
            assert m.resolve().parent==Path(HOSTROOT)
            assert checksum+'  phase2_20261225/'+name in m.read_text().splitlines()
    def note(*args):
        print(dt.datetime.now(dt.timezone.utc).isoformat(),*args,file=sys.stderr,flush=True)
    c=duckdb.connect(config={'threads':1,'memory_limit':'3GB','temp_directory':'','preserve_insertion_order':False})
    def one(q):
        return c.execute(q).fetchone()
    lo,hi=spec['excluded']
    old='bizsource420/pages.parquet'
    check(old,spec['original'])
    assert one(f"select count(*),count(distinct page_id),countif(page_id not between {lo} and {hi}) from '{old}'")== (12596,12596,0)
    # Reconstruct the old IDs from their own frozen frame, never from the new one.
    prior=spec['prior']
    oldframe='childguard1356/combined.parquet'
    check(oldframe,prior['frame'],prior['frame_manifest'])
    c.execute(f"""create temp table former as select page_id from '{oldframe}'
        where page_id not between {lo} and {hi}
        order by sha256(? || cast(page_id as varchar)), page_id limit {prior['requested']}""",[prior['seed']])
    ids=''.join(f'{i}\n' for i, in c.execute('select page_id from former order by page_id').fetchall())
    assert hashlib.sha256(ids.encode()).hexdigest()==spec['prior_ids']
    second=spec['second']
    interim='childguard1428/combined.parquet'
    check(interim,second['frame'],second['frame_manifest'])
    c.execute(f"""create temp table additional as select page_id from '{interim}'
        anti join former using(page_id) where page_id not between {lo} and {hi}
        order by sha256(? || cast(page_id as varchar)), page_id limit {second['requested']}""",[second['seed']])
    ids=''.join(f'{i}\n' for i, in c.execute('select page_id from additional order by page_id').fetchall())
    assert hashlib.sha256(ids.encode()).hexdigest()==spec['second_ids']
    c.execute("insert into former select page_id from additional")
    assert one("select count(*),count(distinct page_id) from former")== (100000,100000)
    frame='childguard1524/combined.parquet'
    check(frame,spec['frame'],spec['frame_manifest'])
    c.execute(f"create view frame as from '{frame}'")
    assert one("select count(*),count(distinct page_id) from frame")== (spec['candidates'],)*2
    c.execute(f"create view pool as select page_id from frame anti join former using(page_id) where page_id not between {lo} and {hi}")
    eligible=one("select count(*) from pool")[0]
    c.execute(f"""create temp table ids as select page_id from pool
         order by sha256(? || cast(page_id as varchar)),page_id limit {spec['requested']}""",[spec['seed']])
    c.execute("""create temp table pages as select page_id,title,rev,nbytes,body,evidence
        from frame semi join ids using(page_id)""")
    assert one(f"select count(*) from pages semi join '{old}' using(page_id)")== (0,)
    assert one("select count(*) from pages semi join former using(page_id)")== (0,)
    assert one("""select count(*),count(distinct page_id),countif(title is null or rev is null or
        nbytes is null or body is null or evidence is null) from pages""")== (spec['requested'],spec['requested'],0)
    note('fixed',spec['requested'],'of',eligible)
    c.execute('create temp table traffic(page_id bigint,day_utc date,ready timestamp,visits bigint)')
    daily=[]
    for i,(key,detail) in enumerate(sorted(spec['days'].items())):
        date=dt.date(2025,1,17)+dt.timedelta(days=i)
        assert key==date.strftime('%Y%m%d')
        ready=dt.datetime.combine(date+dt.timedelta(days=2),dt.time())
        assert ready.isoformat()+'Z'==detail['ready']
        name='partitions/views/'+key+'.parquet'
        check(name,detail['sha256'],detail['manifest'])
        c.execute(f"create or replace view refs as from '{name}'")
        assert one('select count(*),sum(visits),min(day_utc),max(day_utc),min(ready),max(ready) from refs')==(
            detail['rows'],detail['visits'],date,date,ready,ready)
        c.execute("""insert into traffic select p.page_id,v.day_utc,v.ready,sum(v.visits)
            from refs v join pages p on p.page_id=v.page_id and p.title=v.title group by all""")
        stat=c.execute('select count(*),sum(visits) from traffic where day_utc=?',[date]).fetchone()
        daily.append([key,*stat])
        if i%10==0:note('verified',key,*stat)
    assert one("""select count(distinct day_utc),count(*)-count(distinct(page_id,day_utc)),
        countif(visits is null or visits<0 or day_utc is null or ready is null) from traffic""")== (41,0,0)
    c.execute('create temp table edits(page_id bigint,rev bigint,ts timestamp,parent bigint)')
    excluded=[]
    for month,h in sorted(spec['months'].items()):
        name='partitions/events/'+month+'.parquet'
        check(name,h)
        c.execute(f"""create or replace temp table e as
          select p.page_id,v.rev,v.ts,v.parent,v.entity,v.ns,v.title=p.title title_match from '{name}' v
          join pages p on p.page_id=v.page_id where v.ts>=timestamp '2025-01-17' and v.ts<timestamp '2025-03-01'""")
        excluded.append([month,*one("""select countif(entity='page'),countif(entity='revision' and
            (ns=0 and title_match) is not true) from e""")])
        c.execute("""insert into edits select page_id,rev,ts,parent from e where entity='revision' and ns=0 and title_match""")
    assert one('select count(*)-count(distinct rev) from edits')==(0,)
    note('streaming',one("select count(*) from traffic"),one("select count(*) from edits"))
    meta=dict(spec=spec,eligible=eligible,daily=daily,excluded_events=excluded,engine=duckdb.__version__)
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',mtime=0,compresslevel=3) as out:
        out.write((json.dumps(meta,sort_keys=True)+'\n').encode())
        for table,sort in [('pages','page_id'),('traffic','day_utc,page_id'),('edits','ts,rev')]:
            c.execute(f"from {table} order by {sort}")
            while rows:=c.fetchmany(10000):
                out.write((json.dumps([table,rows],default=str,ensure_ascii=False,separators=(',',':'))+'\n').encode())
        out.write(b'"complete"\n')


def pull():
    assert not RAW.exists()
    spec=inputs()
    code=Path(__file__).read_text(encoding='utf8').rsplit('# LOCAL ENTRY',1)[0]
    data=subprocess.run(['ssh','-T','-o','ConnectTimeout=20','-o','BatchMode=yes','-o','ServerAliveInterval=20',
        'gpu04',f'cd {HOSTROOT} && nice -n 19 /data1/jgd/software/miniconda3/bin/python -B -'],
        input=(code+'\nremote_run('+repr(spec)+')\n').encode(),stdout=subprocess.PIPE,check=True).stdout
    assert len(data)<50_000_000 and gzip.decompress(data).endswith(b'"complete"\n')
    DEST.mkdir(parents=True,exist_ok=True)
    with RAW.open('xb') as f:
        f.write(data)
    print('local stream bytes',len(data))


# LOCAL ENTRY
if __name__=='__main__':pull()
