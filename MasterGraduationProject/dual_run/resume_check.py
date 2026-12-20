"""Resume an interrupted diagnostic without modifying the previous session.

Use a new run directory and a new transient model profile per recovery.
Reuse only paired_check's verified, accepted pairs, never a single arm.
"""
import datetime as dt
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from . import candidate, model, paired_check, probe, review_results
from .runtime import ROOT, read

def log(*fields):
    print(dt.datetime.now().isoformat(timespec='seconds'), *fields, flush=True)

def start(module, work, *args):
    with (work / (module + '.log')).open('xb') as output:
        return subprocess.Popen([sys.executable, '-B','-u','-m','dual_run.'+module,
                                 str(work), *args], stdin=subprocess.DEVNULL,
                                stdout=output, stderr=subprocess.STDOUT)

def ready(work, children):
    deadline=time.monotonic()+1000
    while time.monotonic()<deadline:
        if any(child.poll() is not None for child in children):
            raise RuntimeError('Temporary server stopped before readiness')
        if (work/'endpoints.json').exists() and model.profile(work).exists():
            return
        time.sleep(3)
    raise TimeoutError('Service readiness')

def restore(source, work):
    lock=read(source/'paired/lock.json')
    if (source/'paired/complete.json').exists():
        raise ValueError('Already completed')
    if any(candidate.sha(ROOT/k)!=h for k,h in lock['code'].items()):
        raise ValueError('Frozen program differs')
    if candidate.sha(source/'candidate/MANIFEST.json')!=lock['manifest']:
        raise ValueError('Candidate manifest changed')
    if model.profile(work).exists():
        raise FileExistsError('Use a new recovery directory name')
    work.mkdir(exist_ok=False)
    for name in ('candidate','checks-light','checks-scale','paired'):
        shutil.copytree(source/name, work/name)
    shutil.copy2(source/'audit.json',work/'audit.json')
    _,pairs,count=review_results.collect(work,partial=True)
    log(work.name,'resuming',len(pairs),'accepted pairs,',count,'verified calls')
    cards=lock['model']['cards']
    children=[]
    try:
        if not set(cards)<=set(model.available()):
            raise RuntimeError('Original GPU pair unavailable')
        children.append(start('model',work,'--cards',*map(str,cards),'--reasoning'))
        children.append(start('isolated',work))
        ready(work,children)
        log('Rechecking model modes, public schema and remote tools')
        probe.check(work)
        log('Probes done, continuing paired run')
        paired_check.run(work)
        log('All pairs committed')
    finally:
        for flag in ('stop-model','stop-tools'):
            (work/flag).touch()
        for child in children:
            log('Temporary process exit',child.pid,child.wait(timeout=180))
    review_results.report(work)

def main(source):
    if not __debug__:
        raise RuntimeError('Assertions are required')
    for attempt in range(3):
        work=source.parent/('diagnostic_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S'))
        try:
            restore(source,work)
            log('Final directory',work)
            return
        except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
            log('Interrupted',type(exc).__name__,str(exc)[:180])
            if attempt==2 or (work/'paired/complete.json').exists():
                raise
            if (work/'paired/lock.json').is_file():
                source=work
            time.sleep(30)

if __name__=='__main__':
    main(Path(sys.argv[1]).resolve())
