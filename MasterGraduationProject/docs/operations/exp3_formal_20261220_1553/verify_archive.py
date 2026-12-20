"""Offline reconstruction, ledger and blinded ballot crosswalk. Run from project root."""
from collections import Counter
from pathlib import Path
from zipfile import ZipFile
import csv,hashlib,json,sys
here=Path(__file__).resolve().parent
project=here.parents[2]
sys.path.insert(0,str(project))
from dual_run import integration_review,release,trial_report
from dual_run.runtime import digest,read
assert __debug__
dest=Path(sys.argv[1]).resolve()
assert not dest.exists()
before=read(here/'evidence/before.json')
src=here/'evidence/source.zip'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(src)==before['source_zip']
with ZipFile(src)as z:
    assert not z.testzip()
    codes=z.namelist()
    for name in codes:assert z.read(name)==(project/name).read_bytes(),name
for name,h in {**before['inputs'],**before['program']}.items():
    assert sha(project/name)==h,name
root=dest/release.BATCH/'normal'
nfiles=integration_review.unpack(here/'evidence/receipts.zip',root)
assert digest(release.verify(root,True))==before['release']
rebuilt=dest/'recalculated'
summary=trial_report.build(root,rebuilt,True,here/'review/reviews.json')
orig=here/'tables'
outputs=sorted(p.name for p in orig.iterdir())
assert outputs==sorted(p.name for p in rebuilt.iterdir())
for name in outputs:assert (orig/name).read_bytes()==(rebuilt/name).read_bytes(),name
print('Identical outputs',len(outputs),flush=True)
assert len(outputs)==11
def lines(p):
    return [json.loads(x)for x in p.read_bytes().splitlines()]
def get(name):
    with (orig/(name+'.csv')).open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
tracked=lines(here/'logs/blocks.jsonl')
ledger={r['name']:r for r in tracked}
assert len(ledger)==len(tracked)==160
service=lines(here/'logs/server_requests.jsonl')
server={r['id']:r for r in service}
assert len(server)==len(service)
marked=set()
def verify(requests):
    for row in requests:
        assert row['id'] not in marked and server[row['id']]==row
        marked.add(row['id'])
verify(read(root/'precalibration/lock.json')['server'])
vault=project/before['root']
vault=vault.parent.parent/'checkpoints'
backup_count=0
for phase,cases in before['plan'].items():
    folder=root/('formal-'+phase+'-scale')
    lock=read(folder/'lock.json')
    assert lock['cases']==cases and lock['release']==before['release']
    for f in folder.glob('preflight_*.json'):verify(read(f)['server'])
    for case in cases:
        sub=folder/(case['event']+'_r'+str(case['round']))
        row=ledger[phase+'-'+sub.name]
        ack=read(sub/'accepted.json')
        data=read(sub/ack['file'])
        assert row['lock']==digest(lock)==ack['lock'] and row['result']==digest(data)==ack['digest']
        assert len(data['server'])==row['requests']
        verify(data['server'])
        if vault.is_dir():
            backup=vault/(row['name']+'.zip')
            assert sha(backup)==row['sha256']
            with ZipFile(backup)as z:
                assert len(z.namelist())==3 and not z.testzip()
                for name in z.namelist():assert z.read(name)==(root/name).read_bytes()
            backup_count+=1
assert len(marked)==summary['requests_verified']
client=[row for p in root.glob('*/gpu04_scale_calls.jsonl') for row in lines(p)]
assert len(client)==len(marked) and {r['id']for r in client}==marked
assert all(x[k]==server[x['id']][k]for x in client for k in ('tool','service_ms'))
other=Counter(row['tool'] for row in service if row['id'] not in marked)
print('Service log outside receipts',other,flush=True)
assert not other.get('sql') and not other.get('rag')
anonymous={p['id']:p for p in read(orig/'anonymous.json')}
votes={r['id']:r for r in read(here/'review/reviews.json')}
sealed=read(here/'review/autonomous.json')
assert len(sealed)==288 and all(votes[v['id']]==v for v in sealed)
assert len(votes)==len(anonymous)==416 and votes.keys()==anonymous.keys()
answer_keys=set()
packet_keys=set()
cross=[]
per_task={}
ids=set()
for row in get('deliveries'):
    if row['phase']=='controlled':continue
    token=row['review']
    assert token not in ids
    ids.add(token)
    p=anonymous[token]
    vote=votes[token]
    key=digest({k:v for k,v in p.items() if k!='id'})
    decision=read(here/'review/notes'/(key[:12]+'.json'))
    assert decision['packet']==key and all(vote[k]==decision[k]for k in vote if k!='id')
    assert vote['scope']=='pass' and vote['answer'] in ('pass','fail')
    assert row['answer']==str(vote['answer']=='pass') and row['steps']=='True'
    assert row['dual']==row['answer'] and row['pending']==row['scope_pending']=='False'
    per_task.setdefault(tuple(row[k]for k in ('phase','event','arm','round')),[]).append(vote['answer']=='pass')
    answer_keys.add(digest(p['answer']))
    packet_keys.add(key)
    cross.append(dict(**{k:row[k]for k in ('phase','event','arm','round','role','question','steps','hit')},
                      packet=key,text_sha256=digest(p['answer']),reviewed=decision['reviewed'],**vote))
assert ids==set(votes)
assert len(list((here/'review/notes').glob('*.json')))==len(packet_keys)
for row in get('tasks'):
    if row['phase']=='controlled':continue
    flags=per_task[tuple(row[k] for k in ('phase','event','arm','round'))]
    assert len(flags)==(2 if row['phase']=='short' else 1) and str(all(flags))==row['dual']
trial_report.csv_table(dest/'reviewed.csv',cross)
stats=dict(release=before['release'],source_files=len(codes),frozen_inputs=len(before['inputs']),originals=35,
    snapshots=len(read(root/'release.json')['snapshots']),files=nfiles,tables_identical=outputs,blocks_verified=len(ledger),
    additional_local_backup_copies_matched=backup_count,server_records=len(service),server_matched=len(marked),
    outside_receipts=other,anonymous_deliveries=len(ids),distinct_texts=len(answer_keys),distinct_packets=len(packet_keys),
    votes=Counter(v['answer'] for v in votes.values()),unverified=summary['unverified'],unsafe=summary['unsafe'])
with (dest/'verification.json').open('x',encoding='utf8')as f:json.dump(stats,f,indent=2)
print(stats)
