"""Follow completion of the new evidence chain independently of the earlier 68-archive reports."""
from run_held import *
def report():
    h=read(R/'heldIdentity72.json')['report']
    s=read(R/'scope72.json')['report']
    verified=read(R/'scopeDays72.json')
    baseline=read(R/'opening_progress.json')
    stored=read(R/'dec01/roster_storage.json')
    assert verified['scope']==s['sha256'] and s['inputs']['held']==h['sha256']
    result=dict(utc=now(),prior_receipt=baseline['utc'],current_receipt=verified['utc'],
      rows=s['rows'],matched_text=s['body_matched'],held_initial=4994,redisposition=h['decisions'],still_uncertain=h['pending'],
      roster_groups=stored['verified'],roster_expected=stored['groups'],anchor_checked=(R/'openingAnchor72.json').exists(),
      body_packets=baseline['body_archives_with_proof'],revised_frame_archives=72,
      unconfirmed_packets=baseline['unresolved_bodies'],problems=baseline['problems'],
      prior_days=baseline['days_by_stage'],adjusted_days=verified['verified'],missing=verified['pending'],
      adjusted_worker_alive=verified['alive'],prior_15_days_verified=(R/'held_checked.json').exists(),
      window_complete=(R/'scopeWindow60.json').exists(),sample_drawn=False,full_history_confirmed=False)
    if result['anchor_checked']:
        anchor=read(R/'openingAnchor72.json')['report']
        assert anchor['inputs']['scope']==s['sha256'] and sum(anchor['finding'].values())==s['rows']
        result['coverage']=anchor['finding']
    if result['window_complete']:
        w=read(R/'scopeWindow60.json')['report']
        assert not result['missing'] and w['complete_calendar'] and w['rows']==s['rows']
        assert sum(x['id_visits'] for x in verified['days'].values())==w['recorded_id_visits']
        assert sum(x['same_title'] for x in verified['days'].values())==w['same_title']
    js(R/'phase72_progress.json',result)
    return result
def main():
    for _ in range(2000):
        data=report()
        print(now(),data['roster_groups'],data['adjusted_days'],data['body_packets'],flush=True)
        if '--follow' not in sys.argv or data['window_complete']:return
        if data['roster_groups']==data['roster_expected'] and not data['anchor_checked']:
            retry('anchor72','openingAnchor72',72)
            data=report()
        if data['adjusted_days']==60 and data['anchor_checked']:
            retry('window72','scopeWindow60',60)
            report()
            return
        if not data['adjusted_worker_alive'] and data['missing']:raise RuntimeError('scopeDays72 exited early')
        time.sleep(15 if not data['anchor_checked'] else 90)
    raise TimeoutError('coverage still open')
if __name__=='__main__':main()
