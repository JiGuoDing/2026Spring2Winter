"""Stage the tail of a serial first batch on one isolated download lane."""
from base import R,P,source,sha,ensure_space,now,valid
from extend_bodies import choices
import fetch, json, os, argparse

def wait_tail(first):
    """A blocked HTTP call on the reverse lane must end before dual prefetch starts."""
    guard=P/'tmp'/f'serial{first}_tail_v1'/'active.lock'
    if not guard.exists():return
    import msvcrt,time
    with guard.open('r+b') as f:
        for _ in range(600):
            try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            except OSError:time.sleep(1)
            else:return
        raise TimeoutError('reverse download still active')

def safe_gap(paths,i):
    # The sole existing foreground parent scans left to right. Maintain two
    # unstarted predecessors. Never touch its partially written file.
    if i<3:return False
    for p in paths[i-2:i+1]:
        if p.exists() or p.with_suffix(p.suffix+'.incomplete').exists():return False
    return True

def main():
    if os.name!='nt' or not __debug__:raise RuntimeError('requires Windows exclusive rename and assertions')
    parser=argparse.ArgumentParser()
    parser.add_argument('--after1332',action='store_true')
    first=1333 if parser.parse_args().after1332 else 757
    plan=choices(first)
    pin=R/f'ranges_{first}_{first+23}.json'
    progress=R/f'ranges_{first}_{first+23}_progress.json'
    refs=json.loads(pin.read_bytes())
    assert len(plan)==len(refs)==24
    for j,(r,ref) in enumerate(zip(plan,refs),first):
        assert (ref['job'],ref['file'],ref['bytes'],ref['sha256'])==(f'p{j}',r['file'],int(r['bytes']),r['official_sha256'])
    paths=[source(r['file']) for r in plan]
    assert all(p.parent==P/'raw' for p in paths)
    assert (R/f'ranges_{first-24}_{first-1}_progress.json').is_file()
    if first==1333:assert (R/'history_checkpoint1332.json').is_file()
    assert not progress.exists()
    stage=P/'tmp'/f'serial{first}_tail_v1'
    stage.mkdir(exist_ok=False)
    import msvcrt
    with (stage/'active.lock').open('xb+') as guard:
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        stage_tail(paths,progress,refs,stage,pin,plan)

def stage_tail(paths,progress,refs,stage,pin,plan):
    print(now(),'pinned',sha(pin),flush=True)
    for i in reversed(range(3,len(paths))):
        if paths[i].exists():continue
        if not safe_gap(paths,i):break
        ensure_space(230)
        r=plan[i]
        fetch.get_one(r,staging=stage)
        tmp=stage/r['file']
        assert valid(tmp,r)
        if not safe_gap(paths,i) or progress.exists():
            print(now(),'staged only',r['file'],flush=True)
            break
        # Windows os.rename refuses an existing destination. The foreground
        # independently rehashes this input and creates its own source metadata.
        os.rename(tmp,paths[i])
        print(now(),'available',refs[i]['job'],r['official_sha256'],flush=True)
    print(now(),'done',flush=True)

if __name__=='__main__':main()
