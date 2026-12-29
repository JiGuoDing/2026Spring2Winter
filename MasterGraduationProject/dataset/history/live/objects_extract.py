"""Read signed Wikimedia partitions once. No remote writes or use of workload results."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT/'results/live_sources'
RAW = DEST/'objects_stream.json.gz'
HOSTROOT = '/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
SEED = 'live-wiki-candidates-independent-extension-v1|enwiki|20250201|'


def digest(p):
    with Path(p).open('rb') as f:
        h = hashlib.sha256()
        for b in iter(lambda: f.read(2**20), b''):
            h.update(b)
        return h.hexdigest()


def inputs():
    def load(f):
        return json.loads((ROOT/'results'/f).read_bytes())
    review = load('review_status1356.json')
    frame = load('childguard1356.json')
    old = load('bizsource420.json')
    assert frame['report']['combined_sha256'] == review['combined_sha256']
    assert review['continuous'] == 1356 and not review['sample_drawn']
    raw = load('febdays540.json')['report']['inputs']
    assert len(raw['days']) == 41
    assert old['report']['page_bounds'] == [57290653,57354113]
    return dict(seed=SEED, candidate_checkpoint=1356, candidates=review['rows'],
                frame=review['combined_sha256'], frame_manifest=frame['manifest'],
                excluded=old['report']['page_bounds'], original=old['report']['tables']['pages']['sha256'],
                months={'2025-01':raw['jan'], '2025-02':raw['feb']}, days=raw['days'],
                requested=50000, source_code=digest(__file__))


def remote_run(spec):
    import datetime as dt
    import socket
    sys.path.insert(0, 'runtime/python313')
    import duckdb
    assert Path.cwd() == Path(HOSTROOT) and socket.gethostname().split('.')[0] == 'gpu04'
    def check(name,h,manifest=None):
        assert digest(name)==h, name
        if manifest is not None:
            path=Path('..')/manifest
            assert path.resolve().parent==Path(HOSTROOT)
            assert h+'  phase2_20261225/'+name in path.read_text().splitlines()
    def note(*args):
        print(dt.datetime.now(dt.timezone.utc).isoformat(),*args,file=sys.stderr,flush=True)
    c=duckdb.connect(config={'threads':1,'memory_limit':'3GB','temp_directory':'','preserve_insertion_order':False})
    def one(query):
        return c.execute(query).fetchone()
    frame='childguard1356/combined.parquet'
    old='bizsource420/pages.parquet'
    check(frame,spec['frame'],spec['frame_manifest'])
    check(old,spec['original'])
    c.execute(f"create view frame as from '{frame}'")
    assert one("select count(*),count(distinct page_id) from frame")== (spec['candidates'],)*2
    lo,hi=spec['excluded']
    assert one(f"select count(*),countif(page_id not between {lo} and {hi}) from '{old}'")== (12596,0)
    count=one(f"select count(*) from frame where page_id not between {lo} and {hi}")[0]
    c.execute(f"""create temp table ids as select page_id from frame where page_id not between {lo} and {hi}
       order by sha256(? || cast(page_id as varchar)),page_id limit {spec['requested']}""",[spec['seed']])
    c.execute("""create temp table pages as select page_id,title,rev,nbytes,body,evidence
       from frame semi join ids using(page_id)""")
    assert one(f"select count(*) from pages semi join '{old}' using(page_id)")== (0,)
    assert one("""select count(*),count(distinct page_id),countif(title is null or rev is null or
        nbytes is null or body is null or evidence is null) from pages""")== (spec['requested'],spec['requested'],0)
    note('fixed',spec['requested'],'from',count)
    c.execute('create temp table traffic(page_id bigint,day_utc date,ready timestamp,visits bigint)')
    daily=[]
    for i,(key,detail) in enumerate(sorted(spec['days'].items())):
        date=dt.date(2025,1,17)+dt.timedelta(days=i)
        assert key==date.strftime('%Y%m%d')
        ready=dt.datetime.combine(date+dt.timedelta(days=2),dt.time())
        assert detail['ready']==ready.isoformat()+'Z'
        path='partitions/views/'+key+'.parquet'
        check(path,detail['sha256'],detail['manifest'])
        c.execute(f"""create or replace view refs as from '{path}'""")
        assert one('select count(*),sum(visits),min(day_utc),max(day_utc),min(ready),max(ready) from refs')==(
            detail['rows'],detail['visits'],date,date,ready,ready)
        c.execute("""insert into traffic select p.page_id,v.day_utc,v.ready,sum(v.visits)
            from refs v join pages p on p.page_id=v.page_id and p.title=v.title group by all""")
        stat=c.execute('select count(*),sum(visits) from traffic where day_utc=?',[date]).fetchone()
        daily.append([key,*stat])
        if i%5==0:note('verified',key,*stat)
    assert one("""select count(distinct day_utc),count(*)-count(distinct(page_id,day_utc)),
        countif(visits is null or visits<0 or day_utc is null or ready is null) from traffic""")== (41,0,0)
    c.execute('create temp table edits(page_id bigint,rev bigint,ts timestamp,parent bigint)')
    excluded=[]
    for month,h in sorted(spec['months'].items()):
        path='partitions/events/'+month+'.parquet'
        check(path,h)
        c.execute(f"""create or replace temp table e as
          select p.page_id,v.rev,v.ts,v.parent,v.entity,v.ns,v.title=p.title title_match from '{path}' v
          join pages p on p.page_id=v.page_id where v.ts>=timestamp '2025-01-17' and v.ts<timestamp '2025-03-01'""")
        excluded.append([month,*one("""select countif(entity='page'),countif(entity='revision' and
            (ns=0 and title_match) is not true) from e""")])
        c.execute("""insert into edits select page_id,rev,ts,parent from e where entity='revision' and ns=0 and title_match""")
    assert one('select count(*)-count(distinct rev) from edits')==(0,)
    note('streaming',one("select count(*) from traffic"),one("select count(*) from edits"))
    data=dict(spec=spec,eligible=count,daily=daily,excluded_events=excluded,engine=duckdb.__version__)
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',mtime=0,compresslevel=3) as out:
        out.write((json.dumps(data,sort_keys=True)+'\n').encode())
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
if __name__=='__main__':
    pull()
