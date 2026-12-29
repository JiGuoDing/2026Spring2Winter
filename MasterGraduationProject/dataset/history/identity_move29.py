"""Diagnose exact body matches under a different dump title. Does not reassign any page."""
from history_resolve29 import FOUND,DIR,ROLE,verdict
from base import D,R,sha
from jan_ranges import read,save,digest,encoded
from redirect_source import classify
import json,sys,gzip,base64
from collections import Counter
def link(x,r):
    chain=x['move_steps']
    if not chain:return 'no_move'
    old=x['title'].replace(' ','_');last='2025-02-01 00:00:00'
    for j,s in enumerate(chain):
        e=s['event']
        if e['entity']!='page' or e['action']!='move' or e['page_id']!=x['page_id']:return 'other_event'
        if e['ts']<last or j and e['ts']==last:return 'time_uncertain'
        if e['ns'] not in (0,118):return 'unhandled_namespace'
        new=('Draft:' if e['ns']==118 else '')+e['title'].replace(' ','_')
        hits=[m for m in s['matched'] if m['kind']=='move' and m['ts']==e['ts']
              and m['src'].replace(' ','_')==old and m['dst'].replace(' ','_')==new]
        if len(hits)!=1:return 'log_mismatch'
        old=new;last=e['ts']
    if old!=r['observed_title'] or e['ns']!=r['observed_ns']:return 'different_destination'
    return 'corroborated_later_move'

def audit(n,write):
    prefix='opening_late29_%03d'%n
    report=R/(prefix+'.json');signed=read(R/(prefix+'_storage.json'))
    assert __debug__ and set(signed['hosts'])=={'gpu04','gpu05'}
    for v in signed['hosts'].values():
        assert v['receipt']['hashes']['phase2_20261225/'+prefix+'/'+report.name]==sha(report)
    plan=read(report);assert plan['opening']==ROLE
    ledger=DIR/(prefix+'.jsonl.gz')
    assert sha(ledger)==plan['ledger_sha256']
    details=DIR.parent/'missing_feb29.jsonl.gz';prior=R/'missing_feb29.json'
    assert sha(prior)=='074c24f43738b40ba0ff65b68c521c58d6809b5db57ebc3c8bc874de9f09203d'
    assert sha(details)==read(prior)['details_sha256']
    with gzip.open(details) as f:steps={x['page_id']:x for x in map(json.loads,f)}
    path=DIR.parent/'feb29/targets.json.gz'
    assert sha(R/'feb_targets29.json')=='b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'
    assert sha(path)==read(R/'feb_targets29.json')['target_sha256']
    targets={r['page_id']:r for r in json.loads(gzip.decompress(path.read_bytes()))}
    rows=[]
    with gzip.open(ledger) as f:
        for x in map(json.loads,f):
            if x['finding']!='snapshot_label_differs':continue
            e=x['evidence'];k=e['page_id'];rev=e['rev'];t=targets[k];i=e['volume']
            path=FOUND/('%03d.json.gz'%i)
            for v in signed['hosts'].values():
                assert v['receipt']['hashes']['phase2_20261225/'+prefix+'/observations/'+path.name]==sha(path)
            rs=[r for r in json.loads(gzip.decompress(path.read_bytes()))['records'] if r['rev']==rev]
            assert len(rs)==1
            r=rs[0];assert verdict(t,r,True)==x['finding'] and e['payload_sha256']==r['sha256']
            if k in steps:
                step=steps[k];assert step['rev']==t['rev'] and step['title']==t['title']
                match=link(step,r)
            else:match='no_prior_movement_extract'
            kind=classify(gzip.decompress(base64.b64decode(r['content'],validate=True)).decode('utf8'))[0]
            rows.append(dict(page_id=k,rev=rev,volume=i,kind=kind,movement=match,held=True))
    assert len(rows)==plan['findings'].get('snapshot_label_differs',0)
    doc=dict(checkpoint=sha(report),movement=sha(prior),script=sha(D/'identity_move29.py'),rows=rows,
        movement_check=Counter(x['movement'] for x in rows),source_kind=Counter(x['kind'] for x in rows),
        draw_allowed=False,integrated=False,membership_changed=False,used_for_selection=False,
        limits='Exact version and body under later namespace or title. No historical label or role is inferred from a later move.')
    out=R/('identity_move29_%03d.json'%n)
    if write:save(out,encoded(doc))
    assert out.read_bytes()==encoded(doc)
    print(doc['source_kind'],doc['movement_check'],sha(out))
if __name__=='__main__':audit(int(sys.argv[1]),sys.argv[2:]==['--save'])
