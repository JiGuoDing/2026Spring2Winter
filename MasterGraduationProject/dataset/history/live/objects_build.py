"""Materialize the static opening candidate extension and its gated UTC observations."""
import gzip
import hashlib
import json
from pathlib import Path
import sys

if __package__:
    from .objects_extract import ROOT,DEST,RAW,digest,inputs
else:
    from objects_extract import ROOT,DEST,RAW,digest,inputs
sys.path.append(str(ROOT.parents[1]/'design/research/public_data_audit_20261224/.deps'))
import duckdb

TYPES = {
    'pages':'page_id BIGINT,title VARCHAR,rev BIGINT,nbytes BIGINT,body VARCHAR,evidence VARCHAR',
    'traffic':'page_id BIGINT,day_utc DATE,ready TIMESTAMP,visits BIGINT',
    'edits':'page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT'
}
ORDER = {'pages':'page_id','traffic':'day_utc,page_id','edits':'ts,rev'}
MANIFEST = DEST/'objects_manifest.json'


def load(c):
    for table,schema in TYPES.items():
        c.execute(f'create temp table {table} ({schema})')
    with gzip.open(RAW,'rt',encoding='utf8') as stream:
        metadata=json.loads(next(stream))
        assert metadata['spec']==inputs()
        for line in stream:
            chunk=json.loads(line)
            if chunk=='complete':
                assert stream.read()==''
                return metadata
            table,part=chunk
            assert table in TYPES and all(len(row)==len(TYPES[table].split(',')) for row in part)
            columns=[list(column) for column in zip(*part)]
            c.execute(f"insert into {table} select "+','.join('unnest(?)' for _ in columns),columns)
    raise ValueError('No stream end marker')


def validate(c,metadata):
    spec=metadata['spec']
    def one(q):return c.execute(q).fetchone()
    lo,hi=spec['excluded']
    assert one(f"""select count(*),count(distinct page_id),
        countif(page_id between {lo} and {hi} or title is null or nbytes is null or rev is null
          or body is null or evidence is null or page_id<=0) from pages""")== (spec['requested'],spec['requested'],0)
    assert one("""select count(*) from traffic where day_utc not between date '2025-01-17' and date '2025-02-26'
       or ready is null or day_utc is null or visits is null or visits<0 or ready <> day_utc + interval 48 hour""")== (0,)
    assert one("select count(*)-count(distinct(page_id,day_utc)),count(distinct day_utc) from traffic")== (0,41)
    assert [list(row) for row in c.execute("""select strftime(day_utc,'%Y%m%d'),count(*),sum(visits)
       from traffic group by day_utc order by day_utc""").fetchall()]==metadata['daily']
    assert one("""select count(*)-count(distinct rev),countif(ts<timestamp '2025-01-17' or
        ts>=timestamp '2025-03-01' or ts is null) from edits""")== (0,0)
    for t in ('edits','traffic'):
        assert one(f'select count(*) from {t} anti join pages using(page_id)')==(0,)
    ids=''.join(f'{r[0]}\n' for r in c.execute('select page_id from pages order by page_id').fetchall())
    return dict(id_list_sha256=hashlib.sha256(ids.encode()).hexdigest(),
        body=dict(c.execute('select body,count(*) from pages group by 1 order by 1').fetchall()),
        pages_without_visits=one('select count(*) from pages anti join traffic using(page_id)')[0],
        pages_without_edits=one('select count(*) from pages anti join edits using(page_id)')[0],
        complete_first_window=one("""select count(*) from (select page_id from traffic
           where ready<=timestamp '2025-02-01' group by page_id having count(*)=14)""")[0])


def main():
    c=duckdb.connect(config={'threads':1,'memory_limit':'1500MB','temp_directory':''})
    meta=load(c)
    status=validate(c,meta)
    tables={}
    for table,sort in ORDER.items():
        dst=DEST/f'objects_{table}.parquet'
        path=dst.as_posix().replace("'","''")
        if not dst.exists():
            c.execute(f"copy (from {table} order by {sort}) to '{path}' (format parquet,compression zstd)")
        for src,ref in [(table,f"'{path}'"),(f"'{path}'",table)]:
            assert c.execute(f"select count(*) from (from {src} except all from {ref})").fetchone()==(0,)
        tables[table]=dict(file=dst.name,rows=c.execute('select count(*) from '+table).fetchone()[0],
                           sha256=digest(dst),bytes=dst.stat().st_size)
    assert RAW.stat().st_size+sum(t['bytes'] for t in tables.values())<100_000_000
    result=dict(tables=tables,snapshot='2025-02-01T00:00:00Z',candidate_checkpoint=1356,
        cohort='preliminary opening candidate IDs outside the original p325 interval',
        selection='lowest SHA256(seed || decimal page_id), then numeric page_id; no use of activity or workload',
        traffic='UTC day, exact opening title and ID, ready <= request arrival; absent days not imputed',
        edits='UTC mainspace revisions, exact opening title and ID, ts < arrival, January 17 through end of February',
        excluded_event_columns=['month','page_events','revision_not_main_or_title_mismatch'],
        unverified='ID continuity, post-opening body, moves, content validity and population representativeness',
        official_million_draw=False,body_release=False,source=meta,source_stream_sha256=digest(RAW),
        builder_sha256=digest(__file__),engine=duckdb.__version__,**status)
    if not MANIFEST.exists():
        with MANIFEST.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=2,ensure_ascii=False)
            f.write('\n')
    assert json.loads(MANIFEST.read_bytes())==result
    print(tables,status,flush=True)


if __name__=='__main__':main()
