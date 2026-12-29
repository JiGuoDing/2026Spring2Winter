"""Observe original receipts, do not start competing downloads. Recompute after all dates are present."""
from run_evidence import *
from audit_heat import audit
import time
def report():
    progress=read(R/'opening_progress.json')
    disputed=read(R/'openingDisputes68.json')['report']
    verified=read(R/'disputes_checked.json')
    assert disputed['sha256']==verified['ledger_sha256']
    heat=read(R/'revisedHeat07.json')['report']
    assert heat['sha256']==read(R/'revisedHeat07_checked.json')['heat_sha256']
    assert heat['provisional']+heat['withheld_by_body']==disputed['proposed_before_body_checks']
    proof=R/'dec01/roster_storage.json'
    stored=read(proof) if proof.exists() else dict(verified=0,groups=None)
    ready=stored['verified']==stored['groups'] and stored['verified']>0
    days=[(date(2024,12,2)+timedelta(days=x)).strftime('%Y%m%d') for x in range(60)]
    pending=sorted(set(days)-set(progress['matched_days']))
    full=not pending and progress['traffic_complete'] and progress['volume_bins_compared']
    done=R/'revisedHeat60_checked.json'
    if done.exists():
        obj=read(R/'revisedHeat60.json')['report']
        assert ready and full and obj['days']==days and obj['all_days'] and read(done)['heat_sha256']==obj['sha256']
    status=dict(utc=now(),receipt_time=progress['utc'],problems=progress['problems'],
      disputed=disputed['decisions'],original=disputed['original'],after_68_archives=heat['provisional'],
      body_receipts=progress['body_archives_with_proof'],body_intersection=max(progress['body_crosscheck'],68),
      unresolved_bodies=progress['unresolved_bodies'],days=progress['days_by_stage'],matched=len(days)-len(pending),
      pending=pending,december_groups=stored['verified'],december_expected=stored['groups'],
      december_compared=(R/'decemberIdentity.json').is_file(),old_population_window=full,updated_window_checked=done.exists(),
      sample_drawn=False)
    js(R/'revised_progress.json',status)
    return ready,full,status
def follow():
    for _ in range(1440):
        ready,full,s=report()
        print(now(),s['matched'],s['december_groups'],s['body_receipts'],s['unresolved_bodies'],flush=True)
        try:
            if ready and not s['december_compared']:
                run('december','decemberIdentity',1)
            if ready and full and not s['updated_window_checked']:
                if not (R/'revisedHeat60.json').is_file():run('heat','revisedHeat60',60)
                audit(60)
            if report()[2]['updated_window_checked']:return
        except subprocess.CalledProcessError as ex:
            if ex.returncode!=255:raise
            print(now(),'SSH interrupted, verify receipt before retry',flush=True)
            time.sleep(600)
        time.sleep(120)
    raise TimeoutError('Check the remaining dated receipts before restarting the watcher.')
if __name__=='__main__':
    if '--follow' in sys.argv:follow()
    else:print(report()[2])
