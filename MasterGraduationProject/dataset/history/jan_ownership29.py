"""Independent revision-month lookup for all January targets. Do not override the evidence ledger."""
from collections import defaultdict,Counter
from base import db,js
from jan_ranges import *
from jan_download29 import lock
from jan_repair_verify import load_targets

CHECK=WORK/'ownership'
STATUS=R/'jan_ownership29_progress.json'
FINAL=R/'jan_ownership29.json'
DETAIL=WORK/'jan_ownership29.jsonl.gz'
EXTRA={'2024-12':'88ceb428f7025e2111a85e5554d249c59d32b9892e91e24bcaa6840b90bc8761',
       '2025-01':'60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6'}
ROSTERS=R/'tail_two_rosters29.json'
REFERENCE='7f333e1b07045ed4f1dad0c92eb019dae6d10a58140201267159da2165c3fecd'

def identify(t,events):
    if not events:return 'no_event_in_month'
    if len(events)!=1:return 'multiple_events'
    e=events[0]
    if e['page_id']!=t['page_id']:return 'owner_differs'
    if (e['ts'],e['parent'] or 0,e['nbytes'])!=(t['ts'],t['parent'],t['nbytes']):return 'metadata_differs'
    if not e['content_hash']:return 'digest_missing'
    if t.get('expected_digest') and e['content_hash']!=t['expected_digest']:return 'digest_differs'
    if e['ns']!=0 or (e['title'] or '').replace(' ','_')!=t['title']:return 'owner_matches_title_or_namespace_differs'
    return 'same_owner_name_and_metadata'

def month_check(c,month,entries,script):
    root=P/('events' if month in EXTRA else 'earlier')
    f=root/(month+'.parquet');meta=root/(month+'.json')
    info=read(meta)
    assert info['input']==f'2026-11.enwiki.{month}.tsv.bz2' and info['bytes']==f.stat().st_size
    h=EXTRA[month] if month in EXTRA else info['parquet_sha256']
    bind=dict(month=month,metadata=sha(meta),sha256=h,script=script,targets=digest(encoded(entries)))
    path=CHECK/(month+'.json')
    if path.exists():
        doc=read(path)
        assert doc['bind']==bind and doc['rows_sha256']==digest(encoded(doc['rows']))
        assert [r['page_id'] for r in doc['rows']]==[e['page_id'] for e in entries]
        return doc['rows'],sha(path)
    # Single sequential reader. Yield after each 8 MiB to limit local I/O during the main build.
    start=f.stat().st_mtime_ns
    hasher=hashlib.sha256()
    with f.open('rb') as src:
        while part:=src.read(8<<20):
            hasher.update(part)
            time.sleep(.04)
    assert hasher.hexdigest()==h
    revs=[t['rev'] for t in entries]
    q=c.execute("""with wanted as (select unnest(?)::bigint as rev)
        select page_id,rev,ts,parent,nbytes,content_hash,title,ns,source_month,source_row
        from read_parquet(?) join wanted using(rev)
        where entity='revision' and action='create' order by rev,source_row""",[revs,str(f)])
    by_rev=defaultdict(list)
    cols=[r[0] for r in q.description]
    for row in q.fetchall():
        e=dict(zip(cols,row,strict=True));e['ts']=str(e['ts'])
        assert str(e['source_month'])==month
        by_rev[e['rev']].append(e)
    assert f.stat().st_mtime_ns==start and f.stat().st_size==info['bytes']
    result=[]
    for t in entries:
        events=by_rev[t['rev']]
        result.append(dict(page_id=t['page_id'],rev=t['rev'],finding=identify(t,events),events=events))
    save(path,encoded(dict(bind=bind,rows=result,rows_sha256=digest(encoded(result)))))
    return result,sha(path)

def run():
    if not __debug__:raise RuntimeError('assertions required')
    CHECK.mkdir(exist_ok=True)
    assert sha(ROSTERS)==REFERENCE
    refs={x['page_id']:x for x in read(ROSTERS)['rows'] if x['in_january_queue']}
    script=sha(D/'jan_ownership29.py')
    targets=load_targets()
    assert len(targets)==len({v['rev'] for v in targets.values()})==30997
    assert len(refs)==30 and refs.keys()<=targets.keys()
    work=defaultdict(list)
    for pid,t in sorted(targets.items()):work[t['ts'][:7]].append(t)
    assert len(work)==146
    stats=Counter();seen={};proofs={}
    con=db(threads=1,limit='600MB')
    try:
        for m,entries in sorted(work.items(),reverse=True):
            rows,h=month_check(con,m,entries,script)
            for row in rows:
                pid=row['page_id'];assert pid not in seen and row['rev']==targets[pid]['rev']
                if pid in refs:
                    x=refs[pid]
                    event,=row['events']
                    assert event['page_id']==x['event_page_id'] and event['content_hash']==x['event_digest']
                    assert event['source_row']==x['source_row'] and event['source_month']==x['source_month']
                seen[pid]=row;stats[row['finding']]+=1
            proofs[m]=h
            js(STATUS,dict(utc=now(),processed=len(seen),months=len(proofs),expected=30997,months_expected=len(work),
                           script=script,counts=stats,closed=False,draw_allowed=False))
            print(now(),m,len(proofs),len(seen),dict(stats),flush=True)
    finally:con.close()
    assert seen.keys()==targets.keys()
    raw=b''.join(encoded(seen[k]) for k in sorted(seen))
    save(DETAIL,gzip.compress(raw,compresslevel=4,mtime=0))
    assert gzip.decompress(DETAIL.read_bytes())==raw
    summary=dict(processed=len(seen),months=len(proofs),proofs=proofs,script=script,counts=stats,
        detail_sha256=sha(DETAIL),two_rosters_sha256=REFERENCE,closed=True,draw_allowed=False,integrated=False,
        limits='Revision-month lookup, retrospective source. Match is not a body digest check, a continuous history, or a sample decision.')
    save(FINAL,encoded(summary))
    js(STATUS,dict(summary,utc=now()))

if __name__=='__main__':
    with lock('ownership'):run()
