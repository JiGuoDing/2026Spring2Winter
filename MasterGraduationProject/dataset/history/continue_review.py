"""Monitor the fixed cohort and newer body evidence without mixing their denominators."""
from body_extension import build
from run_held import *
def status():
    base=read(R/'phase72_progress.json')
    n=max(i for i in (76,84,108) if (R/f'review{i}.json').exists())
    review=read(R/f'review{n}.json')['report']
    assert review['inputs']['scope']==read(R/'scope72.json')['report']['sha256']
    assert sum(review['review'].values())==base['held_initial']==4994
    assert review['total_checked_text']==review['checked_in_fixed_list']+review['checked_beyond_fixed_list']
    current=dict(utc=now(),review_checkpoint=n,review_of_4994=review['review'],
        reviewed_candidates=review['review_candidates'],opening_text_checked=review['total_checked_text'],
        added_outside_daily_scope=review['checked_beyond_fixed_list'],
        extension_on_daily_scope=review['extension_within_fixed_list'],
        daily_scope_checkpoint=72,daily_scope_rows=base['rows'],days_as_of=base['utc'],
        observed=base['prior_days'],adjusted_days=base['adjusted_days'],remaining=base['missing'],
        counts_need_reconciliation=True,draw_allowed=False)
    for name in ('ranges_061_084','ranges_085_108'):
        f=R/(name+'_progress.json')
        if f.exists():
            r=read(f)
            current[name]={k:r[k] for k in ['utc','verified','remaining','failures']}
    js(R/'body_and_days.json',current)
    print(now(),n,review['review'],current['adjusted_days'],flush=True)
    return current
if __name__=='__main__':
    for _ in range(1920):
        s=status()
        if '--follow' not in sys.argv or (s['review_checkpoint']==108 and not s['remaining']):break
        if s['review_checkpoint']==76 and (R/'extension84.json').exists():
            retry('reconcile','review84',84)
            continue
        if s['review_checkpoint']==84 and (R/'xml108_months18_storage.json').exists():
            build(108)
            retry('reconcile','review108',108)
            continue
        time.sleep(60)
