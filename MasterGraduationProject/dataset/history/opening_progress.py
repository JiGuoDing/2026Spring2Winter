"""Refresh the evidence dashboard and automatically audit paired volume bins after the final dated receipts."""
from audit_opening import get,audit
from land import *
import time
def compare(strict,logged):
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
assert digest(Path('priorHistory01/window.parquet'))==%r
assert digest(Path('idViews01/window.parquet'))==%r
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB'})
c.execute('''create temp table pair as select p.page_id,p.last_day,p.linked_lower_bound,p.disputed,
 p.unambiguous_logged_visits,i.full_period_logged_id,i.id_in_stable_interval,i.exact_in_stable_interval
 from 'priorHistory01/window.parquet' p join 'idViews01/window.parquet' i using(page_id)''')
n,diff,wrong=c.execute('''select count(distinct page_id),count(*) filter(exact_in_stable_interval is distinct from linked_lower_bound),
 count(*) filter(id_in_stable_interval<exact_in_stable_interval) from pair''').fetchone()
assert n==%d and diff==wrong==0
def group(x):
 return f"case when {x} is null then 'unknown' when {x}<1 then 'zero' when {x}<60 then '1-59' when {x}<600 then '60-599' when {x}<6000 then '600-5999' else '6000+' end"
def paired(x,y):
 return c.execute(f"select {group(x)},{group(y)},count(*) from pair group by 1,2 order by 1,2").fetchall()
print(json.dumps(dict(pages=n,known_only=paired('unambiguous_logged_visits','full_period_logged_id'),
    stable_intervals=paired('exact_in_stable_interval','id_in_stable_interval'))))
"""%(strict['summary']['sha256'],logged['summary']['sha256'],strict['summary']['pages'])
    out=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    for k in ['known_only','stable_intervals']:assert sum(x[2] for x in out[k])==out['pages']
    js(R/'prior_bin_check.json',dict(utc=now(),columns=['strict','reported_id','page_count'],sample_drawn=False,**out))
def snapshot():
    conf=get('sampling_design')
    keys=[(date.fromisoformat(conf['traffic_start'])+timedelta(days=i)).strftime('%Y%m%d') for i in range(60)]
    assert keys[-1]=='20250130' and conf['views']==[1,60,600,6000]
    stages={}
    def closed(k):return source('pageviews-'+k+'-user.bz2').exists()
    stages['downloaded']=[k for k in keys if closed(k)]
    for name,folder in [('parsed','views'),('keys_checked','view_keys'),('joint','joint')]:
        stages[name]=[k for k in keys if (P/folder/(k+'.json')).exists()]
    prior=get('prior_storage');s=get('priorHistory01');l=get('idViews01')
    stages.update(uploaded=list(prior['days']),strict=list(s['days']),reported_id=list(l['days']))
    valid=sorted(set(keys).intersection(*(set(xs) for xs in stages.values())))
    exact=total=views=0
    for k in valid:
        a,b=s['days'][k],l['days'][k]
        assert a['source']==b['source']==prior['days'][k]['source']
        assert a['categories']['linked'][1]==b['exact_title'] and a['categories']['name_mismatch'][1]==b['different_title']
        exact+=b['exact_title'];total+=b['reported_id'];views+=a['visits']
    queue=get('ranges_061_084_progress')
    done=[f'p{i:02}' for i in range(61,85) if (P/'expansion'/f'p{i:02}.proof').exists()]
    health=get('health')
    complete=bool(len(valid)==60 and s['summary'] and l['summary'])
    if complete and not (R/'prior_bin_check.json').exists():
        audit()
        compare(s,l)
    results=dict(utc=now(),source_times=[prior['utc'],s['utc'],l['utc'],health['utc']],
        problems=health['problems'],unresolved_bodies=sorted(set(queue['failures'])-set(done)),
        expected=60,days_by_stage={name:len(xs) for name,xs in stages.items()},matched_days=valid,
        logged_visits=views,strict_match=exact,reported_id=total,traffic_complete=complete,
        volume_bins_compared=(R/'prior_bin_check.json').exists(),
        server_worker_state=[s['alive'],l['alive']],body_archives_with_proof=60+len(done),
        body_crosscheck=84 if (R/'bodyMatch84.json').exists() else 60,legacy_additional=2,
        pending_identity=48467,full_history_confirmed=False,sample_drawn=False)
    js(R/'opening_progress.json',results)
    print(now(),results['days_by_stage'],len(done),flush=True)
    return results
if __name__=='__main__':
    for _ in range(1800):
        try:
            r=snapshot()
            if '--follow' not in sys.argv or (r['traffic_complete'] and r['body_crosscheck']==84):break
        except subprocess.CalledProcessError:
            if '--follow' not in sys.argv:raise
        time.sleep(70)
