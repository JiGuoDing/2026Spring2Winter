"""Cross-check class totals and complete the 60-day sensitivity table when its inputs close."""
from run_evidence import *
import time
def reconcile(n):
    item=read(R/f'revisedHeat{n:02}.json')['report']
    audit=read(R/f'revisedHeat{n:02}_checked.json')
    sensitivity=read(R/f'sensitivity{n:02}.json')['report']
    assert item['sha256']==audit['heat_sha256']==sensitivity['inputs']['heat']
    assert item['inputs']['script']==sha(D/'node_heat.py') and sensitivity['inputs']['script']==sha(D/'node_robust.py')
    assert item['all_days']==sensitivity['full_window']==(n==60)
    assert item['provisional']==sum(sensitivity['counts'].values())==sum(k[2] for k in sensitivity['by_band'])
    stable=dict(zip(item['stable_columns'],item['stable']))
    overlap=sensitivity['overlap']
    assert sum(k for _,_,_,k in overlap)==stable['pages']
    assert sum(k for x,y,z,k in overlap if x)==stable['band_changed']
    assert sum(k for x,y,z,k in overlap if y)==audit['alternate_title_assignment'][0]
    assert sum(k for x,y,z,k in overlap if z)==stable['other_owner']
    observed=read(R/'priorHistory01.json')['days']
    assert sum(observed[d]['visits'] for d in item['days'])==sum(item['volume_by_client'].values())
    assert sum(observed[d]['categories'].get('missing_id',[0,0])[1] for d in item['days'])==sum(item['missing_id_by_client'].values())
    if n==60:
        assert item['thresholds']==read(R/'sampling_design.json')['views']
        assert sensitivity['inputs']['anchor']==read(R/'decemberIdentity.json')['report']['sha256']
    result=dict(utc=now(),days=n,provisional=item['provisional'],evidence=sensitivity['counts'],
       either_changed=sum(k for x,y,z,k in overlap if x or y),both_changed=sum(k for x,y,z,k in overlap if x and y),
       shares_by_client={key:item['missing_id_by_client'][key]/v for key,v in item['volume_by_client'].items()},
       pins=[item['sha256'],sensitivity['sha256']],sample_drawn=False,full_history_confirmed=False)
    js(R/f'heatReceipt{n:02}.json',result)
    print(result,flush=True)
def follow():
    for _ in range(1440):
        if (R/'revisedHeat60_checked.json').exists() and (R/'decemberIdentity.json').exists():
            try:
                if not (R/'sensitivity60.json').exists():run('robust','sensitivity60',60)
                return reconcile(60)
            except subprocess.CalledProcessError as ex:
                if ex.returncode!=255:raise
                print(now(),'SSH interrupted, retry after cooldown',flush=True)
        time.sleep(150)
    raise TimeoutError('Missing complete 60-day evidence')
if __name__=='__main__':
    reconcile(7)
    if '--follow' in sys.argv:follow()
