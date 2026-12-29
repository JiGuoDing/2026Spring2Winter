"""Read-only evaluation of a complete-window query projection. Never alters the catalog."""
from base import D, P, R, now, sha
from land import ROOT, remote
from concurrent.futures import ThreadPoolExecutor
import json, subprocess


def choose():
    catalog = json.loads((R/'catalog_xml732_months18.json').read_bytes())
    routed = {row['file']:row for row in catalog['routes'] if row['storage']=='sqlite+zstd'}
    groups = {'gpu04':[], 'gpu05':[]}
    for i in range(1,733):
        job = f'p{i:02}'
        row = json.loads((P/'expansion'/(job+'.proof')).read_bytes())
        ref = routed[row['file']]
        assert row['job']==job and ref['host']==row['host'] and ref['source_sha256']==row['sha256']
        assert ref['directory']==ROOT+'/shards/'+job
        groups[row['host']].append(row)
    for host, group in groups.items():
        group.sort(key=lambda r:(r['counts']['raw_text']/r['bytes'],r['file']))
        groups[host]=[group[(2*j+1)*len(group)//12] for j in range(6)]
    return groups


def run(host, group):
    src = (D/'window_store_node.py').read_text('utf8')
    script = src+'\nfor row in '+repr(group)+': print(json.dumps(probe(row)),flush=True)\n'
    proc = remote(host, 'cd '+ROOT+'/control && nice -n 17 python3 -B -',
                  input=script.encode(),stdout=subprocess.PIPE,timeout=1100)
    items = [json.loads(line) for line in proc.stdout.splitlines()]
    assert [x['job'] for x in items]==[x['job'] for x in group]
    assert all(x['host']==host for x in items)
    return items


def main():
    path = R/'window_store732.json'
    if path.exists():raise FileExistsError(path)
    selected = choose()
    start = now()
    with ThreadPoolExecutor(2) as pool:
        tasks=[pool.submit(run,h,group) for h,group in selected.items()]
        items=[x for task in tasks for x in task.result()]
    keys=('archive','decoded','indexed_rows','active','base_rows','parent_extra',
          'opening','ties','unavailable','visible_bytes','index_bytes','frame_bytes','sidecar_bytes')
    totals={k:sum(x[k] for x in items) for k in keys}
    totals['projection']=sum(totals[k] for k in ('index_bytes','frame_bytes','sidecar_bytes'))
    report=dict(started=start,finished=now(),items=items,totals=totals,
        selection='Per host, six mid-quantiles of decoded text bytes per archive byte from first 732 jobs. Not a probability sample.',
        scope='In-memory only. All timestamp ties before 2024-12-01, subsequent changes to 2025-03-08 exclusive, and one local parent step. Cold sources remain mandatory.',
        sources={f:sha(D/f) for f in ['window_store_node.py','window_store_probe.py','pack_history.py','results/catalog_xml732_months18.json']})
    with path.open('x',encoding='utf8') as f:json.dump(report,f,indent=2)
    print(totals)


if __name__=='__main__':main()
