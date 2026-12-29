"""Read-only acceptance checks. Recheck archived evidence, snapshots, timestamps and access."""
from score import *
from service import read,metadata,deps,authorized
def verify(dst,folder,report):
    summary=load(report/'summary.json')
    for file,h in summary['files'].items():
        path=P/file
        assert sha(path)==h,file
    for file,h in summary['code'].items():assert sha(ROOT/file)==h,file
    db=ro(dst/'lab.db')
    for m in POINTS:
        ref=load(dst/f'ref{m}.json')
        for t in ['scope','edits','screen','markers']:assert read(db,m,t,'A')==ref[t]
        assert not db.execute("select ns,title from pages where m=? and state='visible' group by ns,title having count(*)>1",(m,)).fetchall()
    rows=list(csv.DictReader((report/'requests.csv').open(encoding='utf8')))
    req=[x for t in STARTS for x in load(folder/f'trace{t}.json')]
    assert len(rows)==len(req)==summary['requests']
    events=load(folder/'channels.json')
    b=load(folder/'batches.json')
    for x in events:
        for ev in x['events']:assert ev['prepared']<=ev['data_ready']<=ev['index_ready']<=ev['published']
        for n in x['notes']:assert n['published']<=n['sent']<=n['received']<=n['processed']
    for r,row in zip(req,rows):
        assert str(r['id'])==row['id'] and key(r.get('answer'))==row['answer_sha256']
        assert r['m']==int(row['cut'])
        if 'choose' in r:
            batch=b[r['choose']['batch']]
            assert r['id'] in batch['requests'] and r['decision']<=batch['sent']<=batch['received']<=r['read_start']
        if 'read_end' in r:
            assert r['data']==read(db,r['m'],r['tool'],r['tenant'])
            if r['data']!='DENIED':
                assert r['versions']==metadata(db,r['m'],deps(r['tool']))
                assert authorized(r['tenant'],r['deps'])
        if r['hit']:
            old=req[r['candidate']]
            assert old['answer']==r['answer'] and old['delivered']<=r['decision']
            assert authorized(r['tenant'],r['deps']) and old['tenant']==r['tenant']
            if r['policy']=='active':assert r['versions']==metadata(db,r['m'],r['deps'])
            if r['policy']=='notify':
                seen=[n for c in events if c['start']==r['start'] for n in c['notes'] if n['processed']<=r['decision']]
                assert [n['m'] for n in seen]==r['observed']
                assert not any(set(n['deps'])&set(r['deps']) for n in seen if n['m']>r['old'])
        if r['tag']=='controlled_late':
            assert r['decision']<next(n['sent'] for c in events for n in c['notes'] if n['m']==r['m'])
    print(report.name,'verified',len(rows),'requests;',len(b),'batches')
if __name__=='__main__':verify(P/sys.argv[1],P/sys.argv[1]/sys.argv[2],ROOT/sys.argv[3])
