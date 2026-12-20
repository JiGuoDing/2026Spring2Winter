"""Immutable progress ledger for the measurement. No writes to experiment inputs or trial state."""
from pathlib import Path
import hashlib,json,sys,time,datetime
from zipfile import ZipFile,ZIP_DEFLATED
from collections import Counter
report=Path(__file__).resolve().parent.parent
read=lambda p:json.loads(p.read_bytes())
before=read(report/'evidence/before.json')
root=report.parents[2]/before['root']
vault=root.parent.parent/'checkpoints'
vault.mkdir(exist_ok=True)
ledger=report/'logs/blocks.jsonl'
def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
seen={}
if ledger.exists():
    for line in ledger.read_bytes().splitlines():
        row=json.loads(line);seen[row['name']]=row['result']
def collect():
    for phase,plan in before['plan'].items():
        folder=root/('formal-'+phase+'-scale')
        if not (folder/'lock.json').exists():continue
        lock=read(folder/'lock.json')
        assert lock['cases']==plan and lock['formal'] and lock['release']==before['release']
        assert all(before['program'][k]==v for k,v in lock['program'].items())
        stamp=digest(lock)
        for case in plan:
            d=folder/(case['event']+'_r'+str(case['round']))
            path=d/'accepted.json'
            if not path.exists():continue
            name=phase+'-'+d.name
            ack=read(path)
            assert stamp==ack['lock']
            if name in seen:
                assert seen[name]==ack['digest']
                continue
            src=d/ack['file']
            block=read(src)
            assert block['case']==case and ack['digest']==digest(block)
            assert [x['arm'] for x in block['rows']]==case['order']
            assert [x['position']for x in block['rows']]==[1,2,3,4]
            assert all(row['lock']==stamp and row==read(src.parent/(str(i)+'.json'))for i,row in enumerate(block['rows'],1))
            def ids(calls):
                return sorted((q['id'],q['tool'],q['service_ms']) for q in calls)
            req=[q for row in block['rows']for t in [row['warm'],row['target']['timing']]+([row['competing']['timing']] if phase=='short' else []) for q in t['gpu04']]
            assert ids(req)==ids(block['server']) and len(set(q['id'] for q in req))==len(req)
            out=vault/(name+'.zip')
            if not out.exists():
                with ZipFile(out,'x',ZIP_DEFLATED)as z:
                    for f in [path,src,folder/'lock.json']:z.write(f,f.relative_to(root).as_posix())
            with ZipFile(out)as z:
                assert z.testzip() is None and digest(json.loads(z.read(src.relative_to(root).as_posix())))==ack['digest']
            line=dict(at=now(),name=name,lock=stamp,result=ack['digest'],requests=len(req),sha256=hashlib.sha256(out.read_bytes()).hexdigest())
            with ledger.open('a',encoding='utf-8',newline='\n')as f:f.write(json.dumps(line)+'\n')
            seen[name]=line['result']
if __name__=='__main__':
    assert __debug__ and root.is_dir(),root
    while True:
        collect()
        if len(seen)==160 or '--monitor' not in sys.argv or (vault/'pause').exists():break
        time.sleep(12)
    print(now(),len(seen),Counter(k.split('-')[0]for k in seen))
