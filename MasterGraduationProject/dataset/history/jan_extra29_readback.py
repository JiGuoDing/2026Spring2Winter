"""Read-only check of the packed copy. Does not use transient HTTP work files or start downloads."""
import gzip,json,time,sys
from collections import Counter,defaultdict
from base import D,sha
from jan_ranges import encoded,read,digest
from jan_extra29 import PLAN,FINAL,DETAILS,SOURCE,INDEX,RUN,get_plan,groups,bound,verify_block,assess
from jan_extra29_events import OUT,PRE,EVIDENCE,COMBINED
from jan_event_link29 import decide

def inspect():
    assert __debug__ and sha(PLAN)=='9dbb7f088ba863584f4887596ae4e122c1276c4fce4a57f49c9872b541529c79'
    report=read(FINAL)
    for f,h in report['sha256'].items():assert sha(D/f)==h
    doc=get_plan()
    expected={t['page_id']:t for t in doc['targets']}
    assert len(expected)==len({r['rev'] for r in expected.values()})==640
    inputs=bound()
    ref={r[0]:dict(zip(inputs['columns'],r,strict=True)) for r in inputs['rows'] if r[0] in expected}
    del inputs
    pack=read(INDEX)
    assert sha(SOURCE)==pack['sha256']
    request=read(RUN)
    assert request['plan']==sha(PLAN) and request['jobs']==groups(doc,request['penalty'])
    received={}
    for i,job in enumerate(request['jobs']):
        proof=pack['requests'][f'{i:04d}.json']
        assert proof['request']==digest(encoded(job))
        meta=proof['transfer']
        assert (meta['start'],meta['end'])==(job['start'],job['end'])
        for part,(start,end,pids) in zip(proof['blocks'],job['blocks'],strict=True):
            assert part['start']==start and part['bytes']==end-start+1
            assert (job['xml'],start) not in received
            received[job['xml'],start]=part['digest']
    rows={}
    with SOURCE.open('rb') as f:
        for item,stored in zip(doc['blocks'],pack['blocks'],strict=True):
            assert all(stored[k]==v for k,v in item.items())
            assert stored['local_offset']==f.tell()
            data=f.read(stored['retained_bytes'])
            assert digest(data)==stored['block_sha256']==received.pop((item['xml'],item['start']))
            selection={pid:expected[pid] for pid in item['pages']}
            for row in verify_block(data,selection):
                pid=row['page_id']
                assert pid not in rows
                rows[pid]=row
        assert not f.read(1) and not received
    with gzip.open(DETAILS,'rb') as f:details=list(map(json.loads,f))
    assert len(details)==len(rows)==len(expected)==640
    assert [x['page_id'] for x in details]==sorted(expected)
    results=Counter()
    for obj in details:
        pid=obj['page_id']
        row=rows[pid];t=expected[pid]
        assert all(obj[k]==v for k,v in row.items())
        assert obj['rev']==ref[pid]['rev'] and obj['prior']==t['previous']
        if obj['assessment']=='text_checked':
            assert row['verified'] and t['previous'] in ('absent','unreadable') and ref[pid]['title']==t['title']
            assert assess(ref[pid],dict(row,ties=1))=='text_checked'
        if t['previous']=='different_revision':assert obj['assessment']!='text_checked'
        results[obj['assessment']]+=1
    assert results==report['checked']
    print('verified packed copy',len(pack['blocks']),len(details),dict(results),flush=True)
    if OUT.exists():
        assert sha(COMBINED)==read(OUT)['details_sha256'] and sha(EVIDENCE)==read(PRE)['details_sha256']
        with gzip.open(COMBINED,'rb') as a,gzip.open(EVIDENCE,'rb') as b:
            audited=Counter()
            for rec,x,e in zip(details,map(json.loads,a),map(json.loads,b),strict=True):
                assert rec['page_id']==x['page_id']==e['page_id'] and rec['assessment']==x['body']
                assert decide(rec,e)==x['event']
                audited[x['event']]+=1
            assert audited==read(OUT)['counts']
            print('verified join',dict(audited),flush=True)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    if sys.argv[1:]==['--follow']:
        start=time.monotonic()
        while not (FINAL.is_file() and OUT.is_file()):
            if time.monotonic()-start>6*3600:raise TimeoutError('Still pending')
            time.sleep(15)
    elif len(sys.argv)!=1:raise ValueError('use --follow to wait for both outputs')
    inspect()
