"""Single-thread, in-memory DuckDB audit. Remote inputs are read-only. Receipt stays local."""
import hashlib,json,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
RESULTS=HERE.parents[1]/'results'
DEST=RESULTS/'revision_business420.json'
def read(tag):
    return json.loads((RESULTS/(tag+'.json')).read_bytes())['report']
def sha(buf):
    return hashlib.sha256(buf).hexdigest()

def job():
    facts=read('bizsource420')['tables']
    pairs=read('bizpairs420')
    queries={f.stem:f.read_text(encoding='utf8') for f in sorted(HERE.glob('*.sql'))}
    ref=(HERE/'reference.py').read_text(encoding='utf8')
    args=dict(queries={k:sha(v.encode()) for k,v in queries.items()},
              runner=sha(Path(__file__).read_bytes()),reference=sha(ref.encode()),
              sources={'bizpairs420/pairs.parquet':pairs['sha256'],
                       'bizsource420/traffic.parquet':facts['traffic']['sha256'],
                       'bizsource420/edits.parquet':facts['edits']['sha256']},
              cases=[v['parameters'] for v in read('bizcheck420')['cases']])
    assert len(queries)==8 and len(args['cases'])==2
    worker=ref+'\nqueries='+repr(queries)+'\nargs='+repr(args)+"""
import sys
from pathlib import Path
sys.path.insert(0,'runtime/python313')
import duckdb
assert duckdb.__version__=='1.4.3'
with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'256MB','max_temp_directory_size':'0B'}) as db:
    for key,value in args['sources'].items():
        assert hashlib.sha256(Path(key).read_bytes()).hexdigest()==value
        db.execute(f"create temp table {Path(key).stem} as from '{key}'")
    assert db.execute('''select count(*) from pairs a full join edits b using(page_id,rev,ts,parent)
        where a.page_id is null or b.page_id is null''').fetchone()==(0,)
    assert db.execute('select count(*)=count(distinct rev) from pairs').fetchone()==(True,)
    assert db.execute("select count(*) from traffic where ready>timestamp '2025-02-01'").fetchone()==(0,)
    results=[audit(db,queries,p) for p in args['cases']]
print(json.dumps(dict(cases=results,duckdb=duckdb.__version__)))
"""
    return args,worker

def verify(report,args):
    assert report['inputs']==args and report['duckdb']=='1.4.3'
    assert not any(report[k] for k in ('draw_allowed','sample_drawn','production','requests_generated'))
    assert report['matched']==16
    for case,old,p in zip(report['cases'],read('bizpairs420')['cases'],args['cases'],strict=True):
        assert old['start']==p['start'] and old['stop']==p['stop']
        assert case['events']==case['followup'][0]==old['edits']>=sum(case['followup'][1:])
        assert case['missing_refs']==old['edits']-old['citation_changes']['paired']
        assert case['linked']>=case['reversals']>=0
        assert set(case['outputs'])==set(args['queries'])
        assert case['outputs']['citation_transitions']['rows']==old['citation_changes']['pages']
        assert case['outputs']['attention_on_change']['rows']==case['outputs']['byte_turnover']['rows']<=p['k']

def run():
    args,worker=job()
    if sys.argv[1:]==['--remote']:
        cmd='cd /data1/jgd/workplace/agent_trace_dataset/phase2_20261225 && nice -n 15 env OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python -B -'
        data=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','gpu04',cmd],
            check=True,timeout=50,input=worker.encode(),stdout=subprocess.PIPE).stdout
        report=dict(json.loads(data),inputs=args,matched=16,draw_allowed=False,sample_drawn=False,
                    production=False,requests_generated=False)
        verify(report,args)
        if not DEST.exists():
            with DEST.open('x',encoding='utf8') as f:
                json.dump(dict(utc=datetime.now(timezone.utc).isoformat(),host='gpu04',report=report),f,indent=2)
        assert report==read(DEST.stem)
    elif not sys.argv[1:]:
        verify(read(DEST.stem),args)
    else:
        raise SystemExit('Usage: python business/revisions/check.py [--remote]')
    print('Verified',DEST.name)

if __name__=='__main__':
    run()
