"""Locate all unambiguous January successor chains, including negative controls, on existing indexes."""
import gzip,json,sys
from queue_bridge29 import FILE,ORIGIN,OUT,HOME
from feb_targets29 import manifest,IDX,SUMMARY,locate,verify,decode,sha,digest,encoded,save,read,D,R,now
from collections import Counter
DOC=R/'bridge_index29.json'
PLAN=HOME/'bridge_index29.json.gz'
PIN='840ffa13610b7dc4983faa93325dad5e5e6b3600bc3aa019969c1a8c8dfb515b'
SOURCE='b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d'

def targets():
    assert __debug__ and sha(OUT)==PIN and sha(SUMMARY)==SOURCE
    assert sha(FILE)==read(OUT)['details_sha256'] and sha(ORIGIN)==read(OUT)['source_sha256']
    z=json.loads(gzip.decompress(ORIGIN.read_bytes()))['doc']['events']
    with gzip.open(FILE,'rb') as src:
        unique={r['page_id']:r for r in map(json.loads,src) if r['reason']=='unique_chain'}
    targets={}
    for record in z['rows']:
        e=dict(zip(z['fields'],record,strict=True))
        pid=e['page_id']
        if pid not in unique or e['rev']!=unique[pid]['path'][-1]:continue
        assert pid not in targets and e['title']==unique[pid]['jan_title'] and e['ns']==0
        assert '2025-01-22'<=e['ts']<'2025-02-01' and e['entity']=='revision' and e['action']=='create'
        targets[pid]=dict(page_id=pid,title=e['title'],ts=e['ts'],rev=e['rev'],parent=e['parent'],
            nbytes=e['nbytes'],expected_digest=e['digest'],prior=unique[pid]['result'])
    assert len(targets)==len({t['rev'] for t in targets.values()})==154
    return targets

def build(check):
    items=targets()
    indexes=read(SUMMARY)['indexes']
    seen=set();blocks={};active=[];different=[]
    for n,(a,b,name,h,xml) in enumerate(manifest(),1):
        group={p for p in items if a<=p<=b}
        if not group:continue
        assert not group & seen
        seen.update(group)
        path=IDX/name
        verify(path,h)
        assert indexes[name]['sha256']==sha(path)
        records=locate(path,group)
        for pid,(u,v,title) in records.items():
            row=items[pid]
            title=decode(title)
            row.update(index_title=title,start=u,end_inclusive=v,xml=xml,source_no=n)
            if title!=row['title'].replace(' ','_'):different.append(pid)
            active.append(pid)
            assert blocks.setdefault((xml,u),v)==v
        print(now(),n,len(seen),len(active),flush=True)
    payload=gzip.compress(encoded([items[k] for k in sorted(items)]),mtime=0)
    info=dict(targets=len(items),located=len(active),outside=sorted(items.keys()-seen),
        missing=sorted(items.keys()-set(active)),different_titles=sorted(different),blocks=len(blocks),
        known_bytes=sum(v-k[1]+1 for k,v in blocks.items() if v is not None),open_ends=sum(v is None for v in blocks.values()),
        by_prior=Counter(items[k]['prior'] for k in active),event_length_missing=sum(r['nbytes'] is None for r in items.values()),
        event_digest_missing=sum(not r['expected_digest'] for r in items.values()),sha256=digest(payload),
        source=SOURCE,prior=PIN,script=sha(D/'bridge_index29.py'),outside_candidates=True,draw_allowed=False,integrated=False)
    if not check:save(PLAN,payload);save(DOC,encoded(info))
    assert PLAN.read_bytes()==payload and DOC.read_bytes()==encoded(info)
    print(sha(DOC),info)
if __name__=='__main__':build(sys.argv[1:]==['--check'])
