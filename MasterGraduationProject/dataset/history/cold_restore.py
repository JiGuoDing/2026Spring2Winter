"""Run an in-memory source replay on each host with immutable reference data."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import subprocess
import sys

HERE = Path(__file__).resolve().parent
PRIVATE = HERE/'private'
RESULTS = HERE/'results'
ROOT = '/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
JOBS = {'p21':'gpu04', 'p150':'gpu05'}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def parameters(job):
    host = JOBS[job]
    cat = read(RESULTS/'catalog_xml732_months18.json')
    directory = ROOT+'/shards/'+job
    route, = [r for r in cat['routes'] if r['directory'] == directory]
    assert route['host'] == host and route['storage'] == 'sqlite+zstd'
    assert not any(route['lo'] <= i <= route['hi'] for i in cat['revision_pieces_pending'])
    local = PRIVATE/'expansion'/job
    proof = read(local.with_suffix('.proof'))
    source = read(PRIVATE/'logs'/f'{host}_source_{job}.json')
    stored = read(local.with_suffix('.done'))
    assert source['host'] == stored['ack']['host'] == host
    assert route['manifests'] == [source['manifest'], stored['ack']['manifest']]
    assert route['source_sha256'] == proof['sha256'] == source['hashes']['phase2_20261225/inputs/'+proof['file']]
    assert sha(local.with_suffix('.json')) == source['hashes']['phase2_20261225/inputs/'+job+'.json']
    assert proof['counts'] == stored['summary']
    return dict(host=host, job=job, source=route['source_sha256'], counts=proof['counts'],
                hashes={**source['hashes'], **stored['ack']['hashes']},
                redirect_rule=sha(HERE/'redirect_source.py'), audit_script=sha(HERE/'cold_restore_node.py'),
                catalog_sha256=sha(RESULTS/'catalog_xml732_months18.json'))


def check(job):
    pins = parameters(job)
    dest = RESULTS/f'cold_restore_{job}.json'
    if dest.exists() and '--replay' not in sys.argv:
        report = read(dest)
        assert report['pins'] == pins
        print('saved', job, report['counts'], flush=True)
        return
    program = (HERE/'cold_restore_node.py').read_bytes()+f'\nrun({pins!r})\n'.encode()
    result = subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12',
                             '-o','ServerAliveInterval=20',pins['host'],
                             f'cd {ROOT} && nice -n 18 python3 -I -B -'],
                            input=program,stdout=subprocess.PIPE,check=True,timeout=600)
    report = json.loads(result.stdout)
    assert report['pins'] == pins
    if dest.exists():
        saved = read(dest)
        for k in ('pins','opening_sha256','opening_pages','counts','source_bytes','xml_bytes'):
            assert report[k] == saved[k]
    else:
        with dest.open('x', encoding='utf8') as out:
            json.dump(report,out,indent=2)
            out.write('\n')
    print(job, {k:v for k,v in report.items() if k != 'pins'}, flush=True)


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError('validation requires assertions')
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(check,JOBS))
