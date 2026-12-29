"""Stage a bounded, fixed sequence. Wait for the preceding catalog before writing the next one."""
from resume_body_jobs import *
from next_archives import fetch
def early_window():
    """One additional input only in a gap between finished uploads and the next batch."""
    for first in range(877,684,-24):
        f=R/f'ranges_{first}_{first+23}_progress.json'
        if not f.exists():continue
        if first==877:return 'normal'
        current=read(f)
        if current['failures'] or current['verified']!=24:return 'wait'
        if (R/f'xml{first+23}_months18_storage.json').exists():return 'wait'
        # All planned source downloads have already passed validation. Avoid
        # starting an extra request while the foreground still needs the link.
        future=read(R/f'ranges_{first+24}_{first+47}.json')
        if not all(source(r['file']).is_file() for r in future):return 'wait'
        return 'idle'
    return 'wait'

def early_inputs():
    # This parent exclusively owns 901-924. It never decodes them before
    # checkpoint 900. No extra downloader or writer outside this process.
    from next_archives import prepare_input
    from placement import host_for
    batch=read(R/'ranges_901_924.json')
    plan=choices(901)
    assert len(plan)==len(batch)==24
    for j,r in enumerate(plan,901):
        ref=batch[j-901]
        assert (ref['job'],ref['host'],ref['file'],ref['sha256'],ref['bytes'])==(
          f'p{j}',host_for(j,r['official_sha256']),r['file'],r['official_sha256'],int(r['bytes']))
    for j in sorted(range(901,925),key=lambda i:batch[i-901]['host']!='gpu05'):
        for _ in range(720):
            state=early_window()
            if state=='normal':return
            if state=='idle':break
            time.sleep(10)
        else:return
        ensure_space(230)
        r=plan[j-901]
        try:
            fetch.get_one(r)
            m=prepare_input(j-1,r)
            print(now(),'early input',m['host'],m['job'],flush=True)
        except Exception as ex:
            # A partially acquired file remains resumable by the regular parent.
            print(now(),'early staging paused',type(ex).__name__,str(ex)[:150],flush=True)
            return
def batches():
    if '--after2484' in sys.argv:return range(2485,3109,24)
    if '--after1908' in sys.argv:return range(1909,2485,24)
    if '--after1332' in sys.argv:return range(1333,1909,24)
    if '--after1044' in sys.argv:return range(1045,1333,24)
    if '--after900' in sys.argv:return range(901,1022,24)
    if '--after756' in sys.argv:return range(757,878,24)
    if '--after612' in sys.argv:return range(613,734,24)
    if '--after468' in sys.argv:return range(469,590,24)
    if '--after324' in sys.argv:return range(325,446,24)
    if '--after300' in sys.argv:return (301,)
    if '--after276' in sys.argv:return (277,)
    if '--after252' in sys.argv:return (253,)
    return (229,) if '--after228' in sys.argv else (157,181,205)
def plan():
    for first in batches():
        assert '--run' not in sys.argv
        extend(first)
def wait_review(first):
    """Bound the unreviewed backlog to three dispatches and one prefetched input batch."""
    if first<1333:return
    checkpoint=max(2484 if first>=2485 else 1332,first+23-3*24)
    for _ in range(1440):
        if (R/f'history_checkpoint{checkpoint}.json').is_file():return
        time.sleep(30)
    raise TimeoutError(f'awaiting independent history checks through {checkpoint}')

def follow():
    plan()
    if '--idle-inputs' in sys.argv:
        assert '--after900' in sys.argv and batches()[0]==901
        early_inputs()
    if any(flag in sys.argv for flag in ('--after468','--after612','--after756','--after900','--after1044','--after1332','--after1908','--after2484')):
        # Do not overlap the previous batch's download. Its decoder may keep running.
        prior=batches()[0]-1
        for _ in range(5760 if prior>=1908 else 1440):
            if any((R/x).is_file() for x in (f'ranges_{prior-23}_{prior}_progress.json',f'xml{prior}_months18_storage.json')):break
            time.sleep(30)
        else:raise TimeoutError(f'waiting for inputs through {prior}')
    for first in batches():
        last=first+23
        filename=R/f'xml{last}_months18_storage.json'
        if filename.exists():continue
        wait_review(first)
        ensure_space(230)
        if first in (1909,2485):
            from extend_bodies import prepare_first_1909,prepare_first_2485
            if first==2485:assert len(read(R/'xml2484_months18_storage.json'))==3
            try:
                if first==2485:prepare_first_2485()
                else:prepare_first_1909()
            except (OSError,ValueError,subprocess.SubprocessError) as exc:
                print(now(),'initial staging paused, parent rechecks before use',type(exc).__name__,flush=True)
        # Read only closed official inputs. No intersection with 133-156.
        future=choices(first)
        if first>=2485:
            from extend_bodies import ensure_batch_space
            ensure_batch_space(future)
        for r in future:
            ensure_space(230)
            fetch.run([r])
        for _ in range(960):
            if (R/f'xml{first-1}_months18_storage.json').is_file():break
            time.sleep(30)
        else:raise TimeoutError(first)
        for attempt in range(4):
            ans=subprocess.run([sys.executable,'-u','-X','utf8','resume_body_jobs.py','--run','--start',str(first),'--after-catalog'])
            if filename.is_file():break
            if ans.returncode==0 or attempt==3:raise RuntimeError('inspect checkpoint '+str(last))
            time.sleep(90)
        assert len(read(filename))==3
        print(now(),'published',last,flush=True)
if __name__=='__main__':
    if '--follow' in sys.argv:follow()
    else:plan()
