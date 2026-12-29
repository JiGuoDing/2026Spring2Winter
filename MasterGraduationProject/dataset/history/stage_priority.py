"""Verify two original receipts. Transfer only the second shard's pre-opening index to the join host."""
from body_checkpoint import *
from resume_rosters import transfer
def stage():
    plan=load_json(R/'ranges_229_252.json')
    report={}
    for i in [229,230]:
        for _ in range(120):
            if (home/f'p{i}.proof').is_file():break
            time.sleep(15)
        m=verify(i)
        assert all(m[k]==v for k,v in plan[i-229].items())
        path=home/f'p{i}.tsv.gz'
        dest='shards/p229/opening.tsv.gz' if i==229 else 'priority/p230.tsv.gz'
        if i==230:transfer('gpu04','opening_priority230',{dest:path})
        report[dest]=dict(job=m['job'],sha256=sha(path),lo=m['lo'],hi=m['hi'],source=m['sha256'],
                          manifest=m['receipt'],rows=m['counts']['opening_rows'])
    f=R/'priority_evidence.json'
    if not f.exists():js(f,report)
    assert load_json(f)==report
    print(now(),report,flush=True)
if __name__=='__main__':stage()
