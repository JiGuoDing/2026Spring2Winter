"""Read actual XML revision headers for the 262 mismatches. All post-opening evidence is diagnostic."""
from feb_read29 import WORK,ROWS,PLAN,REPORT,load,fetch
from jan_repair_verify import _decompress,_parse
from jan_ranges import encoded,read,sha,digest,save,P,R,D
from base import db
from collections import Counter,defaultdict
import json,gzip,sys,re
OUT=R/'feb_successors29.json'
DETAIL=P/'tail3108/feb_successors29.jsonl.gz'
PIN='a7e23b14e102f666d39a20272326758b47e615b141aeea771721cabc0d3e1ceb'
CUTOFF='2025-02-01'
STOP='2025-03-08'

def link(wanted,actual,revisions):
    if actual['ts']<CUTOFF:return 'xml_before_cutoff',[]
    if actual['ts']>=STOP:return 'after_observation',[]
    rev=actual['rev'];seen=set();route=[];clock=actual['ts']
    while rev!=wanted['rev']:
        if rev in seen:return 'cycle',route
        seen.add(rev)
        rows=revisions.get(rev,[])
        if not rows:return 'missing_revision',route
        if len(rows)>1:return 'ambiguous',route
        e=rows[0]
        if e['page_id']!=wanted['page_id']:return 'different_owner',route
        if not CUTOFF<=e['ts']<=clock:return 'time_conflict',route
        if rev==actual['rev'] and (actual['ts'],actual['parent'])!=(e['ts'],e['parent']):return 'header_differs',route
        route.append(e);rev=e['parent'];clock=e['ts']
        if not rev:return 'different_root',route
    return ('direct_child' if len(route)==1 else 'later_descendant'),route

def collect():
    assert sha(REPORT)==PIN and sha(ROWS)==read(REPORT)['rows_sha256'] and sha(PLAN)==read(REPORT)['plan']
    with gzip.open(ROWS,'rb') as f:wrong={e['page_id']:e for e in map(json.loads,f) if e['assessment']=='revision_mismatch'}
    assert len(wrong)==262
    refs,seq,jobs=load()
    actual={}
    for job in jobs:
        n=job['number'];xml=seq[n-1][-1]
        if not any(pid in wrong for _,_,ids in job['blocks'] for pid in ids):continue
        buf,meta=fetch(None,xml,job,WORK/f'{n:02d}',False)
        for e in meta['entries']:
            group=set(e['pages'])&wrong.keys()
            if not group:continue
            raw=buf[e['offset']:e['offset']+e['size']]
            assert digest(raw)==e['sha256']
            pages=_parse(_decompress(raw,all(refs[p]['end_inclusive'] is None for p in group)))
            for page in pages:
                pid=int(page.findtext('id'))
                if pid not in group:continue
                t=refs[pid];assert pid not in actual and page.findtext('ns')=='0'
                assert page.findtext('title').replace(' ','_')==t['title'].replace(' ','_')
                r,=page.findall('revision')
                stamp=r.findtext('timestamp');assert re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ',stamp)
                actual[pid]=dict(rev=int(r.findtext('id')),parent=int(r.findtext('parentid') or 0),
                    ts=stamp[:-1].replace('T',' '),block=e['start'],source=n,block_sha256=e['sha256'])
                assert actual[pid]['rev']!=t['rev']
    assert actual.keys()==wrong.keys()
    return {p:refs[p] for p in wrong},actual

def run(check):
    assert __debug__
    targets,observed=collect()
    revs=defaultdict(list)
    source=read(R/'frame_after29.json')
    assert sha(R/'frame_after29.json')=='6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76'
    files={m:P/'events'/(m+'.parquet') for m in ['2025-02','2025-03']}
    hashes={m:sha(f) for m,f in files.items()}
    assert hashes['2025-02']==source['inputs']['partitions/events/2025-02.parquet']
    assert hashes['2025-03']=='d76650e7919524f1174a73a2419546a40e42fe9a5b773febd2db0a3c32902fad'
    with db(threads=1,limit='450MB') as c:
        rows=c.execute("""select page_id,rev,parent,ts::varchar as ts,source_month,source_row from read_parquet(?)
            where ts>='2025-02-01' and ts<'2025-03-08' and entity='revision' and action='create'
            and page_id in (select unnest(?)::bigint) order by ts,source_month,source_row""",
            [[str(f) for f in files.values()],sorted(targets)])
        fields=[k[0] for k in rows.description]
        for row in rows.fetchall():
            e=dict(zip(fields,row,strict=True));revs[e['rev']].append(e)
    result=[]
    for p in sorted(targets):
        reason,path=link(targets[p],observed[p],revs)
        result.append(dict(page_id=p,wanted=targets[p]['rev'],observed=observed[p],reason=reason,route=path))
    payload=gzip.compress(b''.join(encoded(r) for r in result),mtime=0)
    info=dict(script=sha(D/'feb_successors29.py'),source=PIN,months=hashes,checked=len(result),
        earliest=min(v['ts'] for v in observed.values()),latest=max(v['ts'] for v in observed.values()),
        counts=Counter(r['reason'] for r in result),direct_xml=sum(observed[k]['parent']==targets[k]['rev'] for k in observed),
        details_sha256=digest(payload),draw_allowed=False,used_for_selection=False,integrated=False,
        limits='Header and parent links only. A later descendant does not recover the older body. Owner queries limited to these page IDs.')
    if not check:save(DETAIL,payload);save(OUT,encoded(info))
    assert DETAIL.read_bytes()==payload and OUT.read_bytes()==encoded(info)
    print(info['counts'],info['earliest'],info['latest'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--check'])
