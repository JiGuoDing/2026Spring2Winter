"""Measure both physical stores. Construction snapshots do not constitute a release."""
from base import D,P,R,A,T,now,sha
from land import remote,ROOT
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import argparse,json,os,subprocess,stat
from pathlib import Path,PurePosixPath

# Constants retained only for reproducing past receipts and allocation studies.
LIMIT=750_000_000_000
TARGET=700_000_000_000
HOSTS=('gpu04','gpu05')
DATASET_ROOT=str(PurePosixPath(ROOT).parent)
assert PurePosixPath(DATASET_ROOT).name=='agent_trace_dataset'

SCAN=r"""
import json,os,stat,socket
from collections import Counter
from pathlib import Path
root,host=PARAMS
assert socket.gethostname().split('.')[0]==host
root=Path(root)
assert root.resolve()==root and root.is_dir()
seen=set()
amount=Counter()
items=Counter()
unstable=[]
def account(p):
    try:s=p.lstat()
    except FileNotFoundError:
        unstable.append(str(p.relative_to(root)))
        return
    key=(s.st_dev,s.st_ino)
    if key in seen:return
    seen.add(key)
    rel=p.relative_to(root).parts
    label=rel[0] if len(rel)>1 else 'metadata'
    if root.name=='agent_trace_dataset':
        amount[label]+=s.st_blocks*512
        if stat.S_ISREG(s.st_mode):items[label]+=1
        return
    if label=='shards' and len(rel)>2:
        label='shards/'+(p.name if p.name in ('index.sqlite','body.zst','opening.tsv.gz') else 'auxiliary')
    elif label in ('partitions','history289') and len(rel)>2:
        label+='/'+rel[1]
    elif label not in ('inputs','legacy','stub_raw','rosters','population','core','shards','metadata'):
        label='other'
    amount[label]+=s.st_blocks*512
    if stat.S_ISREG(s.st_mode):items[label]+=1
def onerror(ex):raise ex
account(root)
for current,dirs,files in os.walk(root,onerror=onerror,followlinks=False):
    for f in dirs+files:account(Path(current)/f)
print(json.dumps(dict(bytes=sum(amount.values()),parts=amount,files=sum(items.values()),changed_during_scan=len(unstable))))
"""

def scan(host,root=ROOT):
    if root not in (ROOT,DATASET_ROOT):raise ValueError('unknown dataset location')
    code=SCAN.replace('PARAMS',repr((root,host)))
    res=remote(host,'nice -n 15 python3 -B -',input=code.encode(),stdout=subprocess.PIPE,timeout=180)
    return json.loads(res.stdout)

def local():
    # Scope is construction staging only, not the entire disk or any prior thesis experiment.
    roots={'history':P,'timeline':T/'private','source_audit':A/'raw','old_pilot':D.parent/'wikimedia_pilot/private'}
    seen=set()
    totals={}
    def onerror(ex):raise ex
    for label,d in roots.items():
        logical=files=links=changing=0
        for directory,dirs,names in os.walk(d,onerror=onerror,followlinks=False):
            for name in names:
                p=Path(directory)/name
                try:s=p.lstat()
                except FileNotFoundError:
                    changing+=1
                    continue
                if not stat.S_ISREG(s.st_mode):continue
                if s.st_ino:
                    key=(s.st_dev,s.st_ino)
                    if key in seen:
                        links+=1
                        continue
                    seen.add(key)
                logical+=s.st_size
                files+=1
        totals[label]=dict(logical=logical,files=files,duplicate_links=links,changed_during_scan=changing)
    return totals

def inventory(hosts):
    """Reconcile actual bytes on both hosts. Balance is advisory, with no cap."""
    if set(hosts)!=set(HOSTS):raise ValueError('both storage hosts required')
    sums=Counter()
    for data in hosts.values():
        if data['bytes']<=0 or data['bytes']!=sum(data['parts'].values()) or any(x<0 for x in data['parts'].values()):
            raise ValueError('unreconciled storage inventory')
        sums.update(data['parts'])
    total=sum(sums.values())
    gap=abs(hosts['gpu04']['bytes']-hosts['gpu05']['bytes'])
    return dict(physical=total,parts=dict(sums),
                host_fraction={h:v['bytes']/total for h,v in hosts.items()},
                difference_bytes=gap,within_balance_target=10*gap<=total,
                preferred_host=min(HOSTS,key=lambda h:hosts[h]['bytes']) if gap else None,
                stable_paths=all(not v['changed_during_scan'] for v in hosts.values()))

def check(hosts):
    """Reproduce the historical capacity report, including its old budget fields."""
    summary=inventory(hosts)
    total=summary['physical']
    return dict(physical=total,parts=summary['parts'],budget_bytes=LIMIT,target_bytes=TARGET,
                host_fraction=summary['host_fraction'],difference_bytes=summary['difference_bytes'],
                within_balance_target=summary['within_balance_target'],preferred_host=summary['preferred_host'],
                remaining_bytes=LIMIT-total,within_budget=total<=LIMIT,stable_paths=summary['stable_paths'])

def measure(whole_root=False,*,historical=True):
    """The default preserves existing Python callers. New measurements use historical=False."""
    started=now()
    root=DATASET_ROOT if whole_root else ROOT
    with ThreadPoolExecutor(max_workers=3) as pool:
        tasks={h:pool.submit(scan,h,root) for h in HOSTS}
        local_data=pool.submit(local)
        hosts={h:t.result() for h,t in tasks.items()}
    summary=check(hosts) if historical else inventory(hosts)
    return dict(started=started,finished=now(),root=root,hosts=hosts,**summary,
                local_staging=local_data.result(),script=sha(Path(__file__)),frozen_release=False)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--save',type=str)
    parser.add_argument('--whole-root','--require-budget',dest='whole_root',action='store_true',
                        help='require two stable agent_trace_dataset inventories; no size limit')
    args=parser.parse_args()
    result=measure(whole_root=args.whole_root,historical=False)
    if args.save:
        assert args.save.isalnum()
        with (R/f'storage_{args.save}.json').open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    print(json.dumps(result,indent=2))
    if args.whole_root and not result['stable_paths']:
        raise SystemExit('both storage roots must be stable')

if __name__=='__main__':main()
