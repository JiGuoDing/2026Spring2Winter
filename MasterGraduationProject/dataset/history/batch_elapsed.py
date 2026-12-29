"""Freeze intervals across queue boundaries without changing earlier timing evidence."""
from base import D,R,P,datetime,timezone,now,sha
from queue_profile import read,elapsed
from extend_bodies import committed_routes
from pathlib import Path
import re,json,sys

def append_one(n, prior, lines):
    first=n-23
    p=R/f'xml{n}_months18_storage.json'
    stamp=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()
    assert len(committed_routes(n))==n
    prog=read(f'ranges_{first}_{n}_progress')
    plan=read(f'ranges_{first}_{n}')
    assert prog['verified']==len(plan)==24 and not prog['remaining'] and not prog['failures']
    assert sorted(prog['jobs'])==sorted(x['job'] for x in plan)
    a,b=[read(f'xml{i}_months18')['counts'] for i in (n-24,n)]
    assert all(b.get(k,0)-a.get(k,0)==prog['counts'].get(k,0) for k in set(a)|set(b))
    dispatch,=[s for s in lines if re.fullmatch(r'\S+ dispatch '+str(first)+' '+str(n)+r' workers_per_host \d+',s)]
    start=dispatch.split()[0]
    unique,=[s.split()[0] for s in lines if re.fullmatch(r'\S+ verified all revisions( via ledger)? '+str(b['opening_rows']),s)]
    row=dict(end=n,workers=int(dispatch.split()[-1]),dispatch=start,all_proofs=prog['utc'],verified_ids=unique,
        seconds_pre_dispatch=elapsed(prior,start),seconds_dispatch_proofs=elapsed(start,prog['utc']),
        seconds_proofs_to_unique=elapsed(prog['utc'],unique),seconds_unique_to_receipt=elapsed(unique,stamp),
        seconds_between_receipts=elapsed(prior,stamp),opening_rows=b['opening_rows'],revisions=prog['counts']['total'])
    return row,dict(utc=stamp,sha256=sha(p))

def main(n):
    assert n in range(756,1045,24) and __debug__
    obj=read('receipt_timing732')
    for i,s in obj['signed'].items():assert s['sha256']==sha(R/f'xml{i}_months18_storage.json')
    logs=[P/'logs'/f'resume{i}d27.out' for i in (756,900,1044)]
    lines=[line for f in logs for line in f.read_text('utf8',errors='replace').splitlines()]
    for i in range(756,n+1,24):
        row,stamp=append_one(i,obj['signed'][str(i-24)]['utc'],lines)
        obj['signed'][str(i)]=stamp
        obj['batches'].append(row)
    for row in obj['batches']:
        row['revisions_per_dispatch_second']=round(row['revisions']/row['seconds_dispatch_proofs'],2)
        row['revisions_per_interval_second']=round(row['revisions']/row['seconds_between_receipts'],2)
    obj.update(script=sha(D/'batch_elapsed.py'),prior=sha(R/'receipt_timing732.json'),utc=now())
    path=R/f'receipt_timing{n}.json'
    if path.exists():
        saved=read(path.stem)
        obj['utc']=saved['utc']
        assert obj==saved
    else:
        with path.open('x',encoding='utf8') as f:json.dump(obj,f,indent=2)
    print(obj['batches'][-1])

if __name__=='__main__':main(int(sys.argv[1]))
