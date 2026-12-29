"""Measure signed blocks, keeping all candidate layouts in RAM on their original hosts."""
import hashlib
import json
import math
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from body_codec_worker import MODES

D = Path(__file__).resolve().parent
P = D/'private'
R = D/'results'
ROOT = '/data1/jgd/workplace/agent_trace_dataset/phase2_20261225'
HOSTS = ('gpu04', 'gpu05')
QUANTILES = (2, 10, 30, 50, 70, 90, 98)
LIMIT = 24
RUNS = 3
RESULT = R/'body_codec732.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select():
    pins = {h: [] for h in HOSTS}
    catalog = json.loads((R/'catalog_xml732_months18.json').read_bytes())
    files = {v['file']: v['host'] for v in catalog['routes'] if v['storage'] == 'sqlite+zstd'}
    assert len(files) == 732
    for i in range(1, 733):
        job = f'p{i:02}'
        obj = json.loads((P/'expansion'/(job+'.proof')).read_bytes())
        assert files.pop(obj['file']) == obj['host'] and obj['job'] == job
        assert obj['receipt'].endswith('_body_'+job+'.txt')
        c = obj['counts']
        pins[obj['host']].append(dict(job=job, receipt=obj['receipt'], proof_sha256=obj['proof_sha256'],
            raw=c['raw_text'], packed=c['packed_text'], blocks=c['blocks'], pages=c['pre_cutoff_pages'],
            revisions=c['total'] - c.get('future', 0)))
    assert not files
    selected = {}
    for host in HOSTS:
        ranked = sorted(pins[host], key=lambda x: (x['pages'], x['job']))
        assert len(ranked) == 366
        selected[host] = [dict(ranked[q * len(ranked) // 100], percentile=q) for q in QUANTILES]
    return selected


def invoke(host, sources):
    assert host in HOSTS and len(sources) == len(QUANTILES)
    config = dict(sources=sources, host=host, limit=LIMIT, runs=RUNS, pack_sha256=sha(D/'pack_history.py'))
    worker = (D/'body_codec_worker.py').read_text(encoding='utf8') + f'\nworker({config!r})\n'
    cmd = ['ssh', '-T', '-o', 'ConnectTimeout=15', '-o', 'ServerAliveInterval=15', '-o', 'BatchMode=yes',
           host, f'cd {ROOT}/control && nice -n 18 python3 -B -']
    done = subprocess.run(cmd, input=worker.encode(), stdout=subprocess.PIPE, timeout=540, check=True)
    out = [json.loads(s) for s in done.stdout.splitlines()]
    assert [x['job'] for x in out] == [x['job'] for x in sources]
    assert all(x['host'] == host for x in out)
    return out


def summarize(cases):
    total = {k:sum(c[k] for c in cases) for k in ('selected_blocks','chosen_bytes','checked_revisions',
        'empty','original_rebuilt','independent_fallback')}
    summary = {}
    original = sum(x['modes']['existing']['compressed'] for x in cases)
    for m in MODES:
        samples = [x['modes'][m] for x in cases]
        times = sorted(t for row in samples for t in row['read_ns'])
        assert len(times) == RUNS * total['selected_blocks']
        size = sum(x['compressed'] for x in samples)
        summary[m] = dict(compressed=size, ratio_to_existing=round(size/original, 7),
            encode_cpu_s=round(sum(x['encode_cpu_ns'] for x in samples)/1e9, 4),
            reads=len(times), median_ms=round(statistics.median(times)/1e6, 4),
            p95_ms=round(times[math.ceil(.95 * len(times))-1]/1e6, 4),
            bytes_decoded_per_read=round(sum(x['decoded_per_pass'] for x in samples)/total['selected_blocks']),
            smaller_shards=sum(c['modes'][m]['compressed'] < c['modes']['existing']['compressed'] for c in cases))
    return dict(**total, modes=summary)


def verify(obj):
    assert obj['audit_scripts'] == {s:sha(D/s) for s in ('body_codec.py','body_codec_worker.py','pack_history.py')}
    assert obj['catalog_sha256'] == sha(R/'catalog_xml732_months18.json')
    assert obj['summary'] == summarize(obj['cases'])
    assert obj['hosts'] == {h:summarize([x for x in obj['cases'] if x['host']==h]) for h in HOSTS}
    assert len({x['job'] for x in obj['cases']}) == 2 * len(QUANTILES)
    for item in obj['cases']:
        assert item['logical_blocks_equal'] and item['original_index_unchanged']
        assert item['modes']['independent9']['compressed'] <= item['modes']['existing']['compressed']
        assert item['selected_blocks'] <= LIMIT * 2 and item['checked_revisions'] >= item['selected_blocks']
        assert item['modes']['independent9']['frames'] == item['selected_blocks']


def main():
    if not __debug__:
        raise RuntimeError('assertions must remain enabled')
    if not RESULT.exists():
        sources = select()
        started = datetime.now(timezone.utc).isoformat()
        with ThreadPoolExecutor(max_workers=2) as pool:
            tasks = {h:pool.submit(invoke, h, sources[h]) for h in HOSTS}
            results = {h:tasks[h].result() for h in HOSTS}
        cases = [x for h in HOSTS for x in results[h]]
        obj = dict(started=started, finished=datetime.now(timezone.utc).isoformat(),
            audit_scripts={s:sha(D/s) for s in ('body_codec.py','body_codec_worker.py','pack_history.py')},
            catalog_sha256=sha(R/'catalog_xml732_months18.json'), per_host_percentiles=QUANTILES,
            limit_pairs=LIMIT, runs=RUNS, selection='by pre_cutoff_pages, deterministic evenly spaced adjacent pairs',
            changed_dataset=False, candidate_data_on_disk=False, measured_end_to_end=False,
            sources=sources, cases=cases, summary=summarize(cases), hosts={h:summarize(results[h]) for h in HOSTS})
        verify(obj)
        with RESULT.open('x', encoding='utf-8') as out:
            json.dump(obj, out, ensure_ascii=False, separators=(',',':'))
    obj = json.loads(RESULT.read_bytes())
    verify(obj)
    print(json.dumps(obj['summary'], indent=2))


if __name__ == '__main__':
    main()
