"""Check index titles after exactly one XML decoding, and store new indices on gpu05."""
from collections import Counter
import csv,gzip,json,subprocess,sys
import xml.etree.ElementTree as ET
from base import D,R,P,sha
from land import send,remote,ROOT
from tail_stage import save

TAG='tail_snapshot3108'
OUT=R/'tail_snapshot3108_storage.json'
SOURCE=P/'tail3108'

def read(name):
    with gzip.open(SOURCE/('january_'+name+'.csv.gz'),'rt',encoding='utf8',newline='') as f:
        return {int(r['page_id']):r for r in csv.DictReader(f)}

def inputs():
    idx=json.loads((R/'tail_index3108.json').read_bytes())
    first=json.loads((R/'tail_snapshot_first3108.json').read_bytes())
    assert sha(SOURCE/'january_offsets.csv.gz')==idx['offsets_sha256']
    assert sha(SOURCE/'january_targets.csv.gz')==idx['targets_sha256']==first['targets']
    assert first['verified']==first['requested']==9 and not first['failures']
    offsets=read('offsets')
    group=read('targets')
    assert len(offsets)==30997 and offsets.keys()==group.keys()
    stats=Counter()
    for pid,x in offsets.items():
        entry=group[pid]
        assert x['rev']==entry['rev']
        raw=x['title']
        name=ET.fromstring('<title>'+raw+'</title>').text
        if not entry['title']:stats['no_roster_title']+=1
        elif name!=entry['title']:stats['still_different']+=1
        elif raw==name:stats['same_raw']+=1
        else:stats['same_after_xml_decode']+=1
    files=[D/'tail_snapshot_store.py',D/'tail_index.py',D/'tail_snapshot.py',
           R/'tail_index3108.json',R/'tail_snapshot_first3108.json',SOURCE/'january_offsets.csv.gz']
    previous=json.loads((P/'logs/gpu04_janblocks612.json').read_bytes())
    inherited={}
    for name,rec in idx['indices'].items():
        old='phase2_20261225/janblocks612/'+name
        if old in previous['hashes']:
            assert previous['hashes'][old]==rec['sha256']
            inherited[old]=rec['sha256']
        else:
            p=D/rec['path']
            assert p.name==name and sha(p)==rec['sha256']
            files.append(p)
    assert len(inherited)==26 and len(idx['indices'])==68
    for name,x in first['blocks'].items():
        p=SOURCE/'snapshot_first'/name
        assert p.stat().st_size==x['end']-x['start']+1 and sha(p)==x['sha256']
        files.append(p)
    return {TAG+'/'+p.relative_to(D).as_posix():p for p in files},inherited,stats

def check(host,hashes):
    code="""from node_audit import *
expected=%r
for key,h in expected.items():
    p=BASE/key
    assert ROOT in p.parents and p.resolve()==p and digest(p)==h
print(len(expected))
"""%hashes
    count=remote(host,f'cd {ROOT}/control && nice -n 15 python3 -B -',input=code.encode(),
                 stdout=subprocess.PIPE,timeout=150).stdout
    assert int(count)==len(hashes)

def run(upload):
    files,prev,stats=inputs()
    check('gpu04',prev)
    mark=P/'logs'/('gpu05_'+TAG+'.json')
    if upload and not OUT.exists() and not mark.exists():
        remote('gpu05',f'test ! -e {ROOT}/{TAG}',timeout=40)
        send('gpu05',TAG,files)
    ack=json.loads(mark.read_bytes())
    assert ack['host']=='gpu05' and ack['hashes']=={'phase2_20261225/'+k:sha(p) for k,p in files.items()}
    check('gpu05',ack['hashes'])
    proof=dict(gpu04_inherited=prev,gpu05=ack,titles=stats,
        index_count=dict(gpu04=26,gpu05=42),pilot_pages=9,integrated=False,draw_allowed=False)
    save(OUT,json.dumps(proof,sort_keys=True,indent=2).encode())
    print(stats)

if __name__=='__main__':
    assert __debug__
    if sys.argv[1:]==['--plan']:
        files,prev,stats=inputs()
        print(len(files),sum(p.stat().st_size for p in files.values()),stats)
    else:run(sys.argv[1:]==['--publish'])
