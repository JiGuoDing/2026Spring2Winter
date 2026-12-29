"""Freeze local receipt times separately from scheduler handoff times."""
from base import D,P,R,datetime,timezone,sha,now
from queue_profile import read,elapsed
import json,re

def measure():
    lines=(P/'logs/resume756d27.out').read_text('utf8',errors='replace').splitlines()
    saved=R/'receipt_timing732.json'
    old=read(saved.stem) if saved.exists() else None
    stamps={}
    for n in (660,684,708,732):
        p=R/f'xml{n}_months18_storage.json'
        meta=read(f'xml{n}_months18')
        receipt=read(p.stem)
        assert [v['host'] for v in receipt]==['gpu04','gpu05','gpu04']
        evidence=json.loads((P/'logs'/f'gpu04_xml{n}_months18_evidence.json').read_bytes())
        assert all(evidence[k]==v for k,v in receipt[-1].items())
        assert evidence['hashes'][f'phase2_20261225/population/xml{n}_months18.parquet']==meta['opening_sha256']
        stamp=old['signed'][str(n)]['utc'] if old else datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()
        stamps[str(n)]={'utc':stamp,'sha256':sha(p)}
    data=[]
    for n in (684,708,732):
        r=read(f'ranges_{n-23}_{n}_progress')
        assert r['verified']==24 and not r['remaining'] and not r['failures']
        start,=[row for row in lines if re.fullmatch(r'\S+ dispatch '+str(n-23)+' '+str(n)+r' workers_per_host \d+',row)]
        start,workers=start.split()[0],int(start.split()[-1])
        rows=read(f'xml{n}_months18')['counts']['opening_rows']
        unique,=[row.split()[0] for row in lines if re.fullmatch(r'\S+ verified all revisions( via ledger)? '+str(rows),row)]
        prior=stamps[str(n-24)]['utc']
        current=stamps[str(n)]['utc']
        data.append(dict(end=n,workers=workers,dispatch=start,all_proofs=r['utc'],verified_ids=unique,
                seconds_pre_dispatch=elapsed(prior,start),seconds_dispatch_proofs=elapsed(start,r['utc']),
                seconds_proofs_to_unique=elapsed(r['utc'],unique),seconds_unique_to_receipt=elapsed(unique,current),
                seconds_between_receipts=elapsed(prior,current),opening_rows=rows,revisions=r['counts']['total']))
    obj=dict(utc=old['utc'] if old else now(),signed=stamps,batches=data,script=sha(D/'receipt_timing.py'),
             scope='Local creation of two-host storage receipt. Excludes subsequent waiting for next inputs and independent eligibility audit. Not a controlled trial.')
    if old:assert obj==old
    else:
        with saved.open('x',encoding='utf8') as f:json.dump(obj,f,indent=2)
    return data

if __name__=='__main__':
    for item in measure():print(item)
