"""Verify intact source blocks before allowing storage. No use of a later substitute revision."""
from jan_download29 import RAW,WORK,FROZEN,STATE as DOWNLOAD,check,lock,frozen
from jan_ranges import D,R,read,encoded,save,sha,now
from jan_repair_verify import load_targets,verify_block,BlockError
from base import js
from collections import Counter
import time,sys

STATE=R/'jan_verification29_progress.json'
PINS={p:sha(D/p) for p in ['jan_verify29.py','jan_repair_verify.py','jan_download29.py','redirect_source.py']}

def verify(batch,targets,expected_hash):
    key=batch['key']
    home=RAW/key
    index=check(batch,home)
    assert sha(home/'index.json')==expected_hash
    assert index['host']==batch['host'] and index['key']==key and index['xml']==batch['xml']
    records=[]
    with (home/'blocks.bin').open('rb') as f:
        for entry in index['blocks']:
            assert entry['offset']==f.tell()
            blob=f.read(entry['size'])
            subset={pid:targets[pid] for pid in entry['pages']}
            for pid,x in subset.items():
                assert x['xml']==batch['xml'] and x['start']==entry['start']
                assert x['end_inclusive'] in (None,entry['end'])
            checked=verify_block(blob,subset)
            assert [row['page_id'] for row in checked]==sorted(subset)
            for row in checked:
                row.update(block=entry['start'],title_source=subset[row['page_id']]['title_source'])
                records.append(row)
        assert not f.read(1)
    assert len(records)==len({r['page_id'] for r in records})==batch['pages']
    if key=='j29_0001':
        prev={r['page_id']:r for r in read(R/'tail_snapshot_first3108.json')['rows']}
        assert len(prev)==len(records)
        for r in records:
            old=prev[r['page_id']]
            assert r['verified'] and r['digest']==old['sha1'] and r['raw_sha256']==old['raw_sha256']
    record=dict(inputs=PINS,key=key,plan=FROZEN,index_sha256=expected_hash,rows=records,
                integrated=False,full_history=False)
    save(home/'records.json',encoded(record))
    return records,sha(home/'records.json')

def follow(continuous):
    jobs={r['key']:r for r in frozen()};targets=load_targets()
    last=time.monotonic();done={};errors={};reasons=Counter();seen=set();by_title=Counter()
    def progress():
        js(STATE,dict(utc=now(),plan=FROZEN,pins=PINS,completed=len(done),receipts=done,planned=len(jobs),
           checked_pages=len(seen),verified_pages=reasons['ok'],reasons=reasons,title_sources=by_title,block_errors=errors,
           closed=len(done)==len(jobs),integrated=False,draw_allowed=False))
    while True:
        source=read(DOWNLOAD)
        assert source['plan']==FROZEN
        for key,h in sorted(source['receipts'].items()):
            if key in done or key in errors:continue
            try:rows,proof=verify(jobs[key],targets,h)
            except BlockError as ex:
                errors[key]=str(ex);progress()
                print(now(),'check source framing',key,str(ex),flush=True)
                continue
            for row in rows:
                assert row['page_id'] not in seen
                seen.add(row['page_id']);reasons[row['reason']]+=1;by_title[row['title_source']]+=1
            done[key]=proof
            if len(done)==len(jobs):assert seen==targets.keys()
            progress()
            print(now(),key,len(done),'checked',len(seen),'passed',reasons['ok'],flush=True)
            last=time.monotonic()
        if source['closed'] or not continuous:break
        if time.monotonic()-last>2700:raise TimeoutError('no verified block in 45 minutes')
        time.sleep(4)
    if errors:raise RuntimeError('unverified blocks')
    if continuous:assert seen==targets.keys()
    print(now(),'verified',len(done),dict(reasons))

if __name__=='__main__':
    with lock('verify'):follow(sys.argv[1:]==['--follow'])
