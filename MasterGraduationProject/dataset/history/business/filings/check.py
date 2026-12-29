"""Replay the same receipts against a read-only local source and gpu04 Parquet."""
import csv,hashlib,json,subprocess,sys
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
HISTORY=HERE.parents[1]
RESULTS=HISTORY/'results'
SRC=HISTORY/'private/db/finance.duckdb'
OUTPUT=RESULTS/'filing_business_v1.json'
ROOT='/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
SOURCE='260fbc3b9bad4b5e901fe1ccb4050bb16372de5fcf1e4eec377caeef3f27a1bb'
sys.path.append(str(HISTORY.parents[1]/'design/research/public_data_audit_20261224/.deps'))
sys.path.insert(0,str(HERE.parent))
from filings.reference import evaluate,signature

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def inputs():
    source=json.loads((RESULTS/'filing_source_audit.json').read_bytes())
    portable=json.loads((RESULTS/'finance_portable_v1.json').read_bytes())
    assert source['script_sha256']==sha(HERE/'source_audit.py')
    assert source['manifest_sha256']==sha(HISTORY.parent/'unified_timeline/results/finance.csv')
    assert portable['script_sha256']==sha(HERE/'portable.py') and portable['source_sha256']==SOURCE
    assert portable['remote_dir']==ROOT+'/financePortableV1'
    assert set(portable['files'])=={k+'.parquet' for k in ('filing','fact','question_ref','amendment','numeric_fact')}
    queries={f.stem:f.read_text(encoding='utf8') for f in sorted(HERE.glob('*.sql'))}
    assert len(queries)==8
    args=dict(queries={k:hashlib.sha256(v.encode()).hexdigest() for k,v in queries.items()},
         reference=sha(HERE/'reference.py'),runner=sha(Path(__file__)),source_receipt=sha(RESULTS/'filing_source_audit.json'),
         portable_receipt=sha(RESULTS/'finance_portable_v1.json'),source=SOURCE,
         calendar=sha(HISTORY.parent/'unified_timeline/results/calendar.csv'))
    return args,queries,source,portable

def original(queries,source):
    import duckdb
    assert duckdb.__version__=='2.0.1' and sha(SRC)==SOURCE
    config=dict(threads=1,memory_limit='256MB',max_temp_directory_size='0B')
    with duckdb.connect(str(HISTORY/'private/db/full_days.duckdb'),read_only=True,config=config) as catalog:
        rules=catalog.execute("""select tenant,scope,strftime(valid_from,'%Y-%m-%d %H:%M:%S'),
          strftime(valid_until,'%Y-%m-%d %H:%M:%S') from policy order by all""").fetchall()
    with duckdb.connect(str(SRC),read_only=True,config=config) as db:
        return evaluate(db,queries,rules,source),[list(r) for r in rules]

def remote(queries,rules,source,portable):
    payload=dict(queries=queries,rules=rules,source=source,files=portable['files'],
                 directory=portable['remote_dir'],manifest=portable['manifest'],
                 manifest_sha256=portable['manifest_sha256'])
    script=(HERE/'reference.py').read_text(encoding='utf8')+'\nargs='+repr(payload)+"""
import sys
from pathlib import Path
sys.path.insert(0,'runtime/python313')
import duckdb
assert duckdb.__version__=='1.4.3'
base=Path('financePortableV1').resolve()
assert str(base)==args['directory']
manifest=base.parent.parent/args['manifest']
assert manifest.resolve().parent==base.parent
assert hashlib.sha256(manifest.read_bytes()).hexdigest()==args['manifest_sha256']
with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'256MB','max_temp_directory_size':'0B'}) as db:
    for name,info in args['files'].items():
        f=base/name
        assert f.resolve().parent==base and hashlib.sha256(f.read_bytes()).hexdigest()==info['sha256']
        if f.stem=='numeric_fact':
            continue
        # Keep XML in the original immutable file. Only materialize working columns in memory.
        cols='* exclude(source_xml)' if f.stem=='filing' else '*'
        db.execute(f"create temp table {f.stem} as select {cols} from '{f}'")
        assert db.execute(f"select count(*) from {f.stem}").fetchone()[0]==info['rows']
    result=evaluate(db,args['queries'],args['rules'],args['source'])
    print(json.dumps(result))
"""
    proc=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','gpu04',
        'cd '+ROOT+' && nice -n 15 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python -B -'],
        check=True,input=script.encode(),stdout=subprocess.PIPE,timeout=180)
    return json.loads(proc.stdout)

def verify(report,args,source):
    assert report['inputs']==args and report['remote_and_local_equal'] and report['known']==source['known']
    assert report['sha256']==source['sha256']
    assert len(report['daily'])==35 and len(report['additional'])==2 and len(report['denied'])==3
    assert report['comparisons']==8*37 and report['denied_sql_checks']==24
    assert not any(report[k] for k in ('production','requests_generated','draw_allowed','sample_drawn'))
    with (HISTORY.parent/'unified_timeline/results/calendar.csv').open(encoding='utf-8-sig') as f:
        totals={r['day_utc']:int(r['sec_assumed_total']) for r in csv.DictReader(f)}
    for item in report['daily']+report['additional']:
        assert set(item['outputs'])==set(args['queries'])
        assert item['reports']==totals[item.get('day',item.get('stamp','')[:10])]
        assert item['outputs']['latest_report']['rows']==20 and item['questions']==132
        assert item['asset_known']<=item['pair_count']<=20
        assert item['outputs']['working_capital']['rows']==item['outputs']['ranked_evidence']['rows']
    assert report['daily'][0]['reports']==20 and report['daily'][-1]['reports']==34
    assert report['additional'][1]['reports']-report['additional'][0]['reports']==3

def run():
    if not __debug__:
        raise RuntimeError('Assertions required')
    args,queries,source,portable=inputs()
    if sys.argv[1:]==['--remote']:
        local,rules=original(queries,source)
        print('Checked local original',local['comparisons'],flush=True)
        other=remote(queries,rules,source,portable)
        assert local==other
        report=dict(local,inputs=args,rules=rules,remote_and_local_equal=True,production=False,
                    requests_generated=False,draw_allowed=False,sample_drawn=False)
        verify(report,args,source)
        if not OUTPUT.exists():
            with OUTPUT.open('x',encoding='utf8') as f:
                json.dump(dict(utc=datetime.now(timezone.utc).isoformat(),report=report),f,indent=2)
        assert json.loads(OUTPUT.read_bytes())['report']==report
    elif sys.argv[1:]:
        raise SystemExit('Usage: python business/filings/check.py [--remote]')
    report=json.loads(OUTPUT.read_bytes())['report']
    verify(report,args,source)
    print(OUTPUT.name,report['comparisons'],report['denied_sql_checks'],signature(report['daily']))

if __name__=='__main__':
    run()
