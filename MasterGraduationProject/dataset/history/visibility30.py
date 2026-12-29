"""Join successful public lookups. Bad revision is recorded only as inaccessible here."""
from public_recheck30 import *
PINS=['0abe6ca48ad5143ca7d7ee27268ff5d3f700f25ebdadc326e60c1636abdb72bc',
      'a4fc9fd42ab4316db4453f27b3072e798f365980afaa7f7c8a7f94005e3dd4ce',
      '61d2e41c2d31a3d0afb4f12b379fe3a699f0506523e30ed357092ba5718379c0']
def checked(entry,wanted):
    assert entry.get('status',200)==200 and entry['url']==URL
    obj=entry.get('data',entry.get('body'))
    assert 'query' in obj and not any(k in obj for k in ('continue','error','warnings'))
    assert entry['params']==args_for(wanted)
    result=split(obj['query'],wanted)
    assert set(result)==set(wanted)
    return result
def run(write):
    items=scope()
    missing=sorted(k for k,x in items.items() if x['status']!='badrevids')
    original=read(R/'pending_api29.json')
    received={};old={};new={};batches={}
    for name,h in original['batches'].items():
        path=HOME/'pending_api29'/name;assert sha(path)==h
        raw=json.loads(gzip.decompress(path.read_bytes()))
        revs=list(map(int,raw['params']['revids'].split('|')))
        answers=checked(raw,revs)
        for r in answers.keys()&items.keys():
            assert items[r]['status']==answers[r]['status']=='badrevids' and r not in old
            old[r]=name
    for i,h in enumerate(PINS):
        path=WORK/('query_%02d.json.gz'%(i*20))
        assert sha(path)==h
        raw=json.loads(gzip.decompress(path.read_bytes()));batches[path.name]=h
        wanted=missing[i*20:i*20+20]
        assert len(raw['response_sha256'])==64
        answers=checked(raw,wanted)
        for r in answers:
            assert r not in old and r not in new and answers[r]['status']=='badrevids'
            new[r]=path.name
    assert len(old)==80 and len(new)==52 and old.keys()|new.keys()==items.keys()
    for k,p in sorted((old|new).items()):
        received[k]=dict(rev=k,page_id=items[k]['page_id'],original=items[k]['status'],
            evidence=('pending_api29/' if k in old else 'public_recheck30/')+p,public_result='badrevids')
    assert len({r['page_id'] for r in received.values()})==132
    gz=gzip.compress(b''.join(map(encoded,received.values())),mtime=0)
    details=WORK/'visibility30.jsonl.gz';out=R/'visibility30.json'
    doc=dict(total=len(received),prior=len(old),additional=len(new),not_returned=len(received),batches=batches,
             original=API,roster=FROZEN,details_sha256=digest(gz),script=sha(D/'visibility30.py'),acquisition=sha(D/'public_recheck30.py'),
             limits='Public revision lookup at collection time only. No inference of historical absence, deletion or role.',
             membership_changed=False,body_restored=False)
    if write:save(details,gz);save(out,encoded(doc))
    assert details.read_bytes()==gz and out.read_bytes()==encoded(doc)
    print(len(old),len(new),sha(out))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
