"""Validate the signed 1524 extension without changing the earlier 112,596-page projection."""
import gzip
import json
import sys
from pathlib import Path

if __package__:
    from .universe_extract import ROOT,DEST,RAW,LIVE,CHAIN,digest,inputs
else:
    from universe_extract import ROOT,DEST,RAW,LIVE,CHAIN,digest,inputs
sys.path.insert(0,str(ROOT))
from live.objects_build import TYPES,ORDER,duckdb,validate

MANIFEST = DEST/'universe_manifest.json'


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


def disjoint(c,oldfile):
    assert c.execute("select count(*) from pages semi join read_parquet(?) using(page_id)",[str(oldfile)]).fetchone()==(0,)
    assert c.execute("select count(*) from pages where rev<=0 or nbytes<0").fetchone()==(0,)
    assert c.execute("select count(*) from edits where rev<=0 or parent<0 or date_trunc('second',ts)<>ts").fetchone()==(0,)


def main():
    c=duckdb.connect(config={'threads':1,'memory_limit':'1500MB','temp_directory':''})
    meta=load(c)
    status=validate(c,meta)
    disjoint(c,LIVE/'objects_pages.parquet')
    disjoint(c,CHAIN/'universe_pages.parquet')
    tables={}
    for table,sort in ORDER.items():
        dst=DEST/f'universe_{table}.parquet'
        path=dst.as_posix().replace("'","''")
        if not dst.exists():
            c.execute(f"copy (from {table} order by {sort}) to '{path}' (format parquet,compression zstd)")
        for src,ref in [(table,f"'{path}'"),(f"'{path}'",table)]:
            assert c.execute(f"select count(*) from (from {src} except all from {ref})").fetchone()==(0,)
        tables[table]=dict(file=dst.name,rows=c.execute('select count(*) from '+table).fetchone()[0],
                           sha256=digest(dst),bytes=dst.stat().st_size)
    assert RAW.stat().st_size+sum(t['bytes'] for t in tables.values())<100_000_000
    result=dict(tables=tables,snapshot='2025-02-01T00:00:00Z',candidate_checkpoint=1524,
        cohort='preliminary opening candidate IDs outside p325 and the 1356 and 1428 extensions',
        selection='lowest SHA256(seed || decimal page_id), then numeric page_id; no use of activity or workload',
        traffic='UTC day, exact opening title and ID, ready <= request arrival; absent days not imputed',
        edits='UTC mainspace revisions, exact opening title and ID, ts < arrival, January 17 through end of February',
        excluded_event_columns=['month','page_events','revision_not_main_or_title_mismatch'],
        unverified='ID continuity, post-opening body, moves, content validity and population representativeness',
        official_million_draw=False,body_release=False,source=meta,source_stream_sha256=digest(RAW),
        builder_sha256=digest(__file__),validation_sha256=digest(ROOT/'live/objects_build.py'),
        engine=duckdb.__version__,**status)
    if not MANIFEST.exists():
        with MANIFEST.open('x',encoding='utf8') as f:
            json.dump(result,f,indent=2,ensure_ascii=False)
            f.write('\n')
    assert json.loads(MANIFEST.read_bytes())==result
    print(tables,status,digest(MANIFEST),flush=True)


if __name__=='__main__':main()
