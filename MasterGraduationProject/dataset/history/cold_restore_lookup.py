"""Time an isolated cold scan. Only the preparatory selector sees the production index."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import sys

from cold_restore import HERE, PRIVATE, RESULTS, ROOT, JOBS, parameters, sha, read


SELECT = r'''
import gzip,sqlite3
reference = ROOT/'shards'/job
assert digest(reference/'index.sqlite') == index_digest
assert digest(reference/'opening.tsv.gz') == opening_digest
uri=(reference/'index.sqlite').as_uri()+'?mode=ro&immutable=1'
db=sqlite3.connect(uri,uri=True)
db.execute('pragma query_only=on')
db.execute('pragma temp_store=memory')
db.execute('pragma cache_size=-32768')
exclude=set()
with gzip.open(reference/'opening.tsv.gz','rt',encoding='utf8') as stream:
    for line in stream:
        cols=line.split('\t')
        exclude.update([int(cols[1]),int(cols[3])])
exclude.update(r[0] for r in db.execute("select parent from revision where ts>='2024-12-01'"))
selected={}
for row in db.execute("select rev,page,ts,parent,bytes,status,digest from revision where ts<'2024-12-01' order by rev"):
    rid,pid,ts,parent,nb,status,code=row
    if rid in exclude:continue
    # Earliest revision number in twelve equal-width page-ID intervals.
    # Also keep an example of each non-standard status, if available.
    key=(pid-lo)*12//(hi-lo+1) if status=='ok' else status
    selected.setdefault(key,row)
db.close()
print(json.dumps(sorted(selected.values())))
'''


SCAN = r'''
assert __debug__ and Path.cwd()==ROOT and ROOT.resolve()==ROOT
assert socket.gethostname().split('.')[0]==spec['host']
soft,hard=resource.getrlimit(resource.RLIMIT_AS)
resource.setrlimit(resource.RLIMIT_AS,(min(512<<20,soft) if soft>0 else 512<<20,hard))
started=time.perf_counter()
archive=ROOT/'inputs'/spec['file']
assert digest(archive)==spec['sha256'] and archive.stat().st_size==spec['bytes']
# Redirect classification is not required for a by-ID body retrieval.
out={}
observed=Counter()
for rid,row,raw in revisions(archive,spec,lambda text: (None,None,None),observed):
    if rid not in want:continue
    assert row is not None and rid not in out
    pid,rev,ts,parent,size,status,code=row[:7]
    assert pid==want[rid] and ts<'2024-12-01'
    out[rid]=dict(fields=[rid,pid,ts,parent,size,status,code],
                  body_sha256=hashlib.sha256(raw).hexdigest() if raw is not None else None,
                  first_seen_s=round(time.perf_counter()-started,3))
assert set(out)==set(want)
print(json.dumps(dict(scan_s=round(time.perf_counter()-started,3),
                      rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      rows=[out[k] for k in sorted(out)],revisions_scanned=observed['total'])))
'''


def invoke(host, code):
    result=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12',
                           '-o','ServerAliveInterval=20',host,
                           f'cd {ROOT} && nice -n 18 python3 -I -B -'],
                          input=code.encode(),stdout=subprocess.PIPE,check=True,timeout=600)
    return json.loads(result.stdout)


def check(job):
    baseline=read(RESULTS/f'cold_restore_{job}.json')
    pins=parameters(job)
    assert baseline['pins']==pins
    dest=RESULTS/f'cold_restore_lookup_{job}.json'
    if dest.is_file() and '--replay' not in sys.argv:
        saved=read(dest)
        assert saved['source']==pins['source'] and saved['script']==sha(HERE/'cold_restore_lookup.py')
        print('saved',job,saved['scan_s'],flush=True)
        return
    specpath=PRIVATE/'expansion'/(job+'.json')
    spec=read(specpath)
    assert spec['sha256']==pins['source'] and spec['job']==job
    prefix='phase2_20261225/shards/'+job+'/'
    common=(HERE/'cold_restore_node.py').read_text(encoding='utf8')
    # Build two independent processes. Pass no reference values, only the requested
    # (revision, page) identities and the signed source metadata to the second one.
    selector=common.split('def chunks(')[0]
    opts=dict(index_digest=pins['hashes'][prefix+'index.sqlite'],
              opening_digest=pins['hashes'][prefix+'opening.tsv.gz'],job=job,lo=spec['lo'],hi=spec['hi'])
    expected=invoke(pins['host'],selector+'\n'+''.join(f'{k}={v!r}\n' for k,v in opts.items())+SELECT)
    want={r[0]:r[1] for r in expected}
    assert len(want)==len(expected) and len(want)>0
    scan=common.split('def compare(')[0]+f'\nspec={spec!r}\nwant={want!r}\n'+SCAN
    assert 'shards/' not in scan and 'sqlite3.connect' not in scan
    data=invoke(pins['host'],scan)
    assert [r['fields'] for r in data['rows']]==expected
    assert data['revisions_scanned']==pins['counts']['total']
    for row in data['rows']:
        assert (row['body_sha256'] is not None)==(row['fields'][5] in ('ok','empty'))
    data.update(source=pins['source'],job=job,host=pins['host'],spec=sha(specpath),
                script=sha(HERE/'cold_restore_lookup.py'),decoder=pins['audit_script'],
                query_reads_reference_index=False,selector_reads_reference_index=True)
    if not dest.exists():
        with dest.open('x',encoding='utf8') as f:
            json.dump(data,f,indent=2)
            f.write('\n')
    else:
        old=read(dest)
        for k in ('source','spec','decoder','script'):
            assert data[k]==old[k]
        for k in ('fields','body_sha256'):
            assert [r[k] for r in data['rows']]==[r[k] for r in old['rows']]
    print(job,data['scan_s'],data['rss_kib'],[r['fields'][5] for r in data['rows']],flush=True)


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('validation requires assertions')
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(check,JOBS))
