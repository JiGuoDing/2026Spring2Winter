"""Recover a failed archive whose owning worker has recorded a failure. Do not collide with incomplete outputs."""
from expand_ranges import selected,process_one,home,remote,ROOT,now,P,R,json,verify,js,sys,time
def rerun(i):
    job=f'p{i:02}'
    assert 37<=i<=60
    plan=selected()
    progress=json.loads((R/'more_ranges_progress.json').read_bytes())
    assert job in progress['failures']
    r=plan[i-37]
    host='gpu04' if i%2 else 'gpu05'
    assert r['file']==json.loads((R/'more_ranges.json').read_bytes())[i-37]['file']
    if not (home/(job+'.done')).exists():
        checks=f'test ! -e shards/{job}'
        if not (P/'logs'/(host+'_source_'+job+'.json')).exists():
            checks+=f" && test ! -e inputs/{job}.json && test ! -e inputs/{r['file']}"
        remote(host,f'cd {ROOT} && '+checks)
    process_one(i-1,r)
    item=verify(i)
    js(R/(job+'_recovered.json'),dict(utc=now(),host=host,job=job,file=r['file'],counts=item['counts'],
           receipt=item['receipt'],proof_sha256=item['proof_sha256']))
    print(now(),job,'verified',flush=True)
if __name__=='__main__':rerun(int(sys.argv[1]))
