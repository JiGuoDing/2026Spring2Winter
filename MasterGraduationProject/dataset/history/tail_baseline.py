"""Store a frozen sidecar for archive routing and the first 25 complete independent packages."""
from collections import Counter
import json,sys,subprocess
from land import remote,send,ROOT
from base import D,P,R,sha
from tail_stage import plan,save,verify_saved,HOME
from tail_review import groups,targets,summarize_main

TAG='tail_baseline3108'
REPORT=R/'tail_independent3108.json'
OUT=R/'tail_baseline3108_storage.json'

def fixed():
    selected,review=targets()
    items=plan()
    split={p for p,h,j in groups(items)}
    roll=Counter()
    proofs={}
    for r in items:
        if r['kind']!='independent':continue
        data=verify_saved(r)
        item=summarize_main(r,split,selected,review)
        roll.update(item['outcomes'])
        proofs[r['job']]=dict(**item,hash=sha(HOME/(r['job']+'.proof')),remote_manifest=data['proof_sha256'],
             host=r['host'],opening_sha256=sha(HOME/(r['job']+'.tsv.gz')))
    assert len(proofs)==25 and sum(roll.values())==542
    return dict(per_archive=proofs,totals=roll,integrated=False,draw_allowed=False,
       route_sha256=sha(R/'tail_routes3108.json'),placement_sha256=sha(R/'tail_placement3108.json'))

def material():
    report=fixed()
    save(REPORT,json.dumps(report,sort_keys=True,indent=2).encode())
    common=[REPORT,R/'history_checkpoint3108.json',R/'tail_routes3108.json',R/'tail_placement3108.json',
            R/'tail_legacy3108.json',R/'tail_january3108.json',R/'tail_diagnosis4848272.json',
            R/'tail_split3108/4848272.json',R/'tail_recovery3108.json',R/'historical_exception.json',
            D/'tail_baseline.py',D/'tail_routes.py',D/'tail_legacy.py',D/'tail_legacy_node.py',
            D/'tail_january.py',D/'tail_recovery.py',D/'tail_xml_diagnosis.py',D/'tail_join.py',
            D/'tail_review.py',D/'tail_stage.py',D/'tail_acquire.py',D/'tail_node.py']
    for p in common:
        if not p.is_file():raise FileNotFoundError(p.name)
    a=P/'tail3108'
    data={'gpu04':[a/'needs3108.csv.gz',a/'legacy_frame.json.gz',a/'january_targets.csv.gz'],
          'gpu05':[a/'legacy_opening.tsv.gz',a/'evidence3108.json.gz',a/'january_ordinary.csv.gz',
                   a/'january_legacy.csv.gz',a/'january_unrouted.csv.gz']}
    for job,info in report['per_archive'].items():
        data[info['host']].append(HOME/(job+'.proof'))
    for h in data:
        data[h]={TAG+'/'+p.relative_to(D).as_posix():p for p in common+data[h]}
    return data

def deliver(upload):
    evidence={}
    for host,files in material().items():
        mark=P/'logs'/(host+'_'+TAG+'.json')
        hashes={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
        if not mark.exists() and upload and not OUT.exists():
            remote(host,'test ! -e '+ROOT+'/'+TAG,timeout=60)
            send(host,TAG,files)
        ack=json.loads(mark.read_bytes())
        assert ack['hashes']==hashes and ack['host']==host and ack['files']==len(files)
        assert ack['bytes']==sum(p.stat().st_size for p in files.values())
        code="""from node_audit import *
a=%r
assert socket.gethostname()==a['host']
manifest=BASE/a['manifest']
assert manifest.resolve()==manifest and manifest.parent==ROOT
assert manifest.read_text().splitlines()==[v+'  '+k for k,v in sorted(a['hashes'].items())]
for k,v in a['hashes'].items():
    p=BASE/k
    assert p.resolve()==p and (ROOT/'tail_baseline3108') in p.parents and digest(p)==v
print(digest(manifest))
"""%ack
        check=remote(host,f'cd {ROOT}/control && nice -n 15 python3 -B -',
            input=code.encode(),stdout=subprocess.PIPE,timeout=90).stdout.decode().strip()
        evidence[host]=dict(receipt=ack,manifest_sha256=check)
    save(OUT,json.dumps(evidence,sort_keys=True,indent=2).encode())
    return {h:x['receipt']['files'] for h,x in evidence.items()}

if __name__=='__main__':
    assert __debug__
    if sys.argv[1:]==['--prepare']:
        item=fixed()
        save(REPORT,json.dumps(item,sort_keys=True,indent=2).encode())
        print(item['totals'])
    elif sys.argv[1:]==['--plan']:print({h:len(files) for h,files in material().items()})
    else:print(deliver(sys.argv[1:]==['--publish']))
