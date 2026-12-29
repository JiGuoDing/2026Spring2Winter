"""Bind the signed SQL against signed gpu04 inputs in memory. No dataset writes."""
from hashlib import sha256
from functools import lru_cache
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SQL = HERE.parent
RESULTS = SQL.parent / 'results'
SCHEMA = HERE / 'schema.json'
BASE = '/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
POLICY = 'tenant varchar,scope varchar,valid_from timestamp,valid_until timestamp'
SOURCES = {'': ('bizcheck420', 'query_sha256'),
           'extended': ('bizmore420', 'sql'),
           'versions': ('bizpairs420', 'query_hashes'),
           'rolling': ('windowcalc564', 'inputs.sql'),
           'relations': ('relations588', 'inputs.sql'),
           'audience': ('audience612', 'inputs.sql'),
           'revisions': ('revision_business420', 'inputs.queries'),
           'filings': ('filing_business_v1', 'inputs.queries')}


@lru_cache(None)
def receipt(name):
    data = json.loads((RESULTS / (name + '.json')).read_bytes())
    return data.get('report', data)


def files():
    pinned = {}
    for folder, (name, field) in SOURCES.items():
        hashes = receipt(name)
        for part in field.split('.'):
            hashes = hashes[part]
        for stem, expected in hashes.items():
            f = SQL / folder / (stem + '.sql')
            if sha256(f.read_text(encoding='utf8').encode()).hexdigest() != expected:
                raise ValueError(f'Historical SQL digest differs: {f}')
            pinned[f.relative_to(SQL).with_suffix('').as_posix()] = f
    if set(pinned.values()) != set(SQL.rglob('*.sql')) or len(pinned) != 65:
        raise ValueError('Expected the 65 reviewed scripts only')
    return dict(sorted(pinned.items()))


def tables():
    wiki = {'bizsource420/' + k + '.parquet': v['sha256']
            for k, v in receipt('bizsource420')['tables'].items()}
    wiki.update({k: receipt(k.split('/')[0])['sha256'] for k in (
        'daymatch420/cells.parquet', 'bizmore420/edit_size.parquet', 'bizpairs420/pairs.parquet')})
    wiki.update({'financePortableV1/' + k: v['sha256']
                 for k, v in receipt('finance_portable_v1')['files'].items() if k != 'numeric_fact.parquet'})
    return wiki


def args():
    return dict(sources=tables(), root=BASE, policy=POLICY,
                params=receipt('bizcheck420')['cases'][0]['parameters'],
                queries={k: v.read_text(encoding='utf8') for k, v in files().items()})


PROBE = """
import datetime, hashlib, json, re, sys
from pathlib import Path
sys.path.insert(0,'runtime/python313')
import duckdb
assert Path.cwd()==Path(arg['root']) and duckdb.__version__=='1.4.3'
out=dict(duckdb=duckdb.__version__,inputs={},outputs={})
with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'256MB','max_temp_directory_size':'0B'}) as db:
    for name,expected in arg['sources'].items():
        f=Path(name)
        assert f.resolve().is_relative_to(Path.cwd()) and hashlib.sha256(f.read_bytes()).hexdigest()==expected
        table=f.stem
        fields='* exclude(source_xml)' if table=='filing' else '*'
        db.execute(f"create view {table} as select {fields} from '{f}'")
        out['inputs'][table]=dict(file=name,sha256=expected,columns=[x[:2] for x in db.execute(f'describe {table}').fetchall()])
    db.execute("create temp table policy("+arg['policy']+")")
    out['inputs']['policy']=dict(columns=[x[:2] for x in db.execute('describe policy').fetchall()])
    params=dict(arg['params'],clock=datetime.datetime(2025,2,1),report_day=datetime.date(2024,12,31),
                tenant='alpha',days=7)
    for name,sql in arg['queries'].items():
        assert len(db.extract_statements(sql))==1
        values={k:params[k] for k in set(re.findall(r'\\$([a-z_]+)',sql))}
        out['outputs'][name]=[x[:2] for x in db.execute('describe '+sql,values).fetchall()]
print(json.dumps(out))
"""


def run():
    if sys.argv[1:] not in (['--capture'], ['--remote-check']):
        raise SystemExit('Usage: probe.py --capture | --remote-check')
    cmd = ('cd ' + BASE + ' && nice -n 15 env OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 '
           '/data1/jgd/software/miniconda3/bin/python -B -')
    worker = 'arg=' + repr(args()) + '\n' + PROBE
    result = subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=8','gpu04',cmd],
                            check=True, input=worker.encode(), stdout=subprocess.PIPE, timeout=100)
    value = json.loads(result.stdout)
    if sys.argv[1] == '--capture':
        with SCHEMA.open('x', encoding='utf8', newline='\n') as f:
            f.write(json.dumps(value, indent=2, sort_keys=True) + '\n')
    if value != json.loads(SCHEMA.read_bytes()):
        raise ValueError('Remote input or output schema differs')
    print('DuckDB', value['duckdb'], len(value['inputs']), 'relations,', len(value['outputs']), 'bound SELECT schemas')


if __name__ == '__main__':
    run()
