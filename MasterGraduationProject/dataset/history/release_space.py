"""Reconcile two physical roots, then compare alternative permanent layouts. Read only."""
from base import D,R,rows,sha,now
from storage_budget import HOSTS,LIMIT,TARGET,DATASET_ROOT,ROOT,measure,check,inventory,local,remote
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json,sys,subprocess

DETAIL=r"""
from pathlib import Path
from collections import Counter
import os,socket,json,stat
root,host=PARAMS
base=Path(root)
assert base.resolve()==base and base.is_dir() and socket.gethostname().split('.')[0]==host
seen=set()
parts=Counter()
phase=Counter()
links=0
def take(p):
    global links
    s=p.lstat()
    k=s.st_dev,s.st_ino
    if k in seen:
        links+=1
        return
    seen.add(k)
    labels=p.relative_to(base).parts
    n=s.st_blocks*512
    if labels and labels[0]=='phase2_20261225':
        label=labels[1] if len(labels)>1 else 'metadata'
        if label=='shards' and len(labels)>3:label+='/'+p.name
        if label not in ('inputs','shards','history289','population','rosters','partitions') and not label.startswith('shards/'):label='other'
        phase[label]+=n
        parts[labels[0]]+=n
    else:parts[labels[0] if len(labels)>1 else 'metadata']+=n
def fail(exc):raise exc
take(base)
for folder,dirs,files in os.walk(base,followlinks=False,onerror=fail):
    dirs.sort(key=lambda d:(d=='phase2_20261225',d))
    for name in dirs+sorted(files):take(Path(folder)/name)
print(json.dumps(dict(bytes=sum(parts.values()),parts=parts,phase=phase,duplicate_links=links,changed_during_scan=0)))
"""

def detailed(*,historical=True):
    def scan(h):
        src=DETAIL.replace('PARAMS',repr((DATASET_ROOT,h)))
        data=remote(h,'nice -n 16 python3 -B -',input=src.encode(),stdout=subprocess.PIPE,timeout=120)
        return json.loads(data.stdout)
    started=now()
    with ThreadPoolExecutor(3) as pool:
        stage=pool.submit(local)
        hosts=dict(zip(HOSTS,pool.map(scan,HOSTS)))
    reconcile=check if historical else inventory
    summary=reconcile(hosts)
    full=dict(started=started,finished=now(),root=DATASET_ROOT,hosts=hosts,local_staging=stage.result(),**summary)
    phase={h:dict(bytes=sum(hosts[h]['phase'].values()),parts=hosts[h]['phase'],changed_during_scan=0) for h in HOSTS}
    return full,dict(root=ROOT,hosts=phase,**reconcile(phase))

GB=10**9
ALLOCATIONS={'archive':200*GB,'history_and_evidence':180*GB,'window':185*GB,
             'cold_index':90*GB,'services_and_workload':45*GB}

def load(name):
    return json.loads((R/(name+'.json')).read_bytes())

def layout(totals):
    if set(totals)!=set(ALLOCATIONS) or any(type(v)!=int or v<0 for v in totals.values()):
        raise ValueError('missing or invalid byte counts')
    if sum(ALLOCATIONS.values())!=TARGET or TARGET>=LIMIT:raise ValueError('reserve not reconciled')
    used=sum(totals.values())
    overs={k:totals[k]-v for k,v in ALLOCATIONS.items() if totals[k]>v}
    return dict(bytes_by_type=totals,total=used,remaining=LIMIT-used,over_by_type=overs,
                fits_total=used<=LIMIT,meets_plan=used<=TARGET and not overs)

def verify_storage(root):
    """Require reconciled, nonempty data on each machine, regardless of size."""
    if root['root']!=DATASET_ROOT or set(root['hosts'])!=set(HOSTS):raise ValueError('both dataset roots required')
    current=inventory(root['hosts'])
    if current['physical']!=root['physical'] or not current['stable_paths'] or not root['stable_paths']:
        raise ValueError('wrong physical totals or unstable host')
    return dict(allocated=current['physical'],within_balance=current['within_balance_target'],
                preferred_next_host=current['preferred_host'])

def physical_gate(root):
    """Historical budget comparison for existing release_space756 artifacts only."""
    counted=verify_storage(root)['allocated']
    return dict(allocated=counted,remaining=LIMIT-counted,within_budget=counted<=LIMIT,
                within_balance=10*abs(root['hosts']['gpu04']['bytes']-root['hosts']['gpu05']['bytes'])<=counted,
                preferred_next_host=min(HOSTS,key=lambda h:root['hosts'][h]['bytes']))

def compare(full,phase):
    totals=physical_gate(full)
    if phase['root']!=ROOT or not phase['stable_paths']:raise ValueError('invalid subdirectory scan')
    if any(full['hosts'][h]['parts']['phase2_20261225']!=phase['hosts'][h]['bytes'] for h in HOSTS):
        raise ValueError('two scans straddle writes, retry')
    ref=R/'annual_archive_routes.csv'
    assert sha(ref)==load('route_coverage660')['inventory_sha256']
    raw=rows(ref)
    assert len(raw)==len({r['file'] for r in raw})==3449
    archive=sum(int(r['source_bytes']) for r in raw)
    planned={x['file']:x for x in raw}
    # Only count decoded shards from this checkpoint, no prefetched archive bytes.
    meta=load('xml756_months18')
    catalog=load('catalog_xml756_months18')
    actual=[v for v in catalog['routes'] if v['storage']=='sqlite+zstd']
    assert len(actual)==len({r['file'] for r in actual})==meta['archive_count']==756
    assert all(r['source_sha256']==planned[r['file']]['sha256'] for r in actual)
    raw_seen=sum(int(planned[r['file']]['source_bytes']) for r in actual)
    parts=phase['parts']
    if phase['physical']!=sum(parts.values()):raise ValueError('invalid physical inventory')
    decoded=sum(v for k,v in parts.items() if k.split('/')[0]=='shards')
    index=parts['shards/index.sqlite']
    text=parts['shards/body.zst']
    if not (0<=text-meta['counts']['packed_text']<=4096*(756+1)):raise ValueError('shards no longer match checkpoint')
    fixed=full['physical']-parts['inputs']-decoded
    compressed=load('cold_indexes708')
    keep=compressed['levels']['3']['compressed']/compressed['original']
    blocks=load('body_codec_roundtrip732')['summary']
    frame_9=blocks['new_bytes']/blocks['old_bytes']
    sample=load('window_store732')
    assert all(sha(D/f)==h for f,h in sample['sources'].items())
    s=sample['totals']
    assert len(sample['items'])==12 and s['base_rows']+s['parent_extra']==s['active']
    ratios=[(x['index_bytes']+x['frame_bytes']+x['sidecar_bytes'])/x['archive'] for x in sample['items']]
    window=s['projection']/s['archive']
    mult=archive/raw_seen
    cold=round(mult*index*keep)
    def scenario(factor):
        return layout(dict(archive=archive,history_and_evidence=ALLOCATIONS['history_and_evidence'],
               window=round(archive*factor),cold_index=cold,
               services_and_workload=ALLOCATIONS['services_and_workload']))
    return dict(physical_now=totals,observed=dict(originals_for_decoded=raw_seen,all_archives=archive,
        inputs_including_staged=parts['inputs'],decompressed_products=decoded,body=text,index=index,
        all_other_current=fixed,window_output_per_source_byte=window,window_range=[min(ratios),max(ratios)]),
        planning_bytes=ALLOCATIONS,reserve=LIMIT-TARGET,
        full_derivatives_fixed_others=archive+round(mult*decoded)+fixed,
        full_with_both_compressions_fixed_others=archive+round(mult*(decoded-index-text+text*frame_9))+cold+fixed,
        scenarios={'observed_mix':scenario(window),'double_window_ratio':scenario(2*window),
                   'largest_sample_ratio':scenario(max(ratios))},
        constraints='Nonrandom archive mix. Full alternatives freeze other files. Window alternatives charge full planned history and workload allowances, plus estimated cold indexes. No realized savings. No evidence of release eligibility.',
        release=False,sources={p:sha(R/(p+'.json')) for p in ['xml756_months18','catalog_xml756_months18',
            'window_store732','cold_indexes708','body_codec_roundtrip732']},script=sha(D/'release_space.py'))

def main():
    if not __debug__:raise ValueError('require checks')
    if sys.argv[1:]==['--check']:
        result=verify_storage(measure(whole_root=True,historical=False))
        print(json.dumps(result))
        return
    if sys.argv[1:]!=['--record756']:raise SystemExit('use --check for current footprint or --record756 once')
    path=R/'release_space756.json'
    if path.exists():raise FileExistsError(path)
    assert (R/'xml756_months18_storage.json').exists()
    # Share the exact inode set across the whole tree and all subtotals.
    full,phase=detailed()
    obj=compare(full,phase)
    obj.update(full=full,phase=phase,utc=now())
    with path.open('x',encoding='utf8') as f:json.dump(obj,f,indent=2)
    print(obj['physical_now'],obj['observed'])
    print({s:v['total'] for s,v in obj['scenarios'].items()})

if __name__=='__main__':main()
