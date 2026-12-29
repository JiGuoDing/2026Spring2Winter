"""Reconcile one cumulative checkpoint. Never draw, exclude or update a population."""
from datetime import datetime,timedelta
from collections import Counter
from base import P,D,R,sha
from jan_ranges import encoded,save,read
from frame_proposal29 import HOME,DIR,verify_storage,lines
from history_checkpoint_late29 import key
from history_speed29 import LOG,PLAN,PIN,CHECKS,END,measure
from archive_frame29 import bundle
from sample_design import quotas
import gzip,sys

def impacts(trial,current,previous):
    rows=trial['rows']
    proposed={tuple(x['cell']):x['proposed'] for x in rows}
    before=quotas(proposed,1000000)
    assert set(current|previous)<=proposed.keys()
    assert before=={tuple(x['cell']):x['trial_quota'] for x in rows}
    joint=current+previous
    assert all(x['prior_or_active_review']==joint[tuple(x['cell'])] for x in rows)
    estimates={}
    for k,delta in [('hold_current',current),('hold_current_and_prior',joint)]:
        alt={s:pop-delta[s] for s,pop in proposed.items()}
        recalculated=quotas(alt,1000000)
        shift={s:recalculated[s]-a for s,a in before.items()}
        assert sum(shift.values())==0
        estimates[k]=dict(reviewed=sum(delta.values()),population=sum(alt.values()),
            unknown_review=sum(n for s,n in delta.items() if s[2]==-1),
            unknown_quota=sum(n for s,n in recalculated.items() if s[2]==-1),
            reassigned=sum(v for v in shift.values() if v>0),changed=sum(v!=0 for v in shift.values()),
            by_cell=[dict(cell=s,held=delta[s],population=alt[s],quota=recalculated[s],change=shift[s]) for s in sorted(alt)])
    return estimates

def speed(n,checkpoint):
    assert sha(PLAN)==PIN
    jobs=read(PLAN)['jobs'];records=[];transferred={}
    for row in (P/'logs/historyShip29a.out').read_text('utf8').splitlines():
        t,host,k,count=row.split()
        if int(k)>n:continue
        assert k not in transferred and jobs[int(k)-1]['host']==host
        transferred[k]=datetime.fromisoformat(t)
    for row in LOG.read_text('utf8').splitlines():
        t,host,k,*_=row.split()
        if int(k)>n:continue
        j=CHECKS/('%03d.json'%int(k))
        assert sha(j)==checkpoint['proofs'][k]
        job=jobs[int(k)-1]
        assert host==job['host'] and job['seq']==int(k)
        records.append(dict(time=t,host=host,volume=int(k),compressed=job['bytes'],
             method='primary',targets=len(job['pages']),**read(j)['counts']))
    assert len(records)==len(transferred)==n
    split=END+timedelta(minutes=15)
    end=max(datetime.fromisoformat(x['time']) for x in records)+timedelta(microseconds=1)
    assert end>split
    impact=measure(records,split,end)
    impact['signed_before_start']=sum(t<split for t in transferred.values())
    impact['signed_in_window']=sum(split<=t<end for t in transferred.values())
    impact['initial_undecoded']=impact['signed_before_start']+impact['amounts']['volumes']-n
    assert impact['initial_undecoded']+impact['signed_in_window']==impact['amounts']['volumes']
    return impact

def run(n,write):
    assert __debug__ and n in [80,92]
    names=['opening_late29_%03d'%n,'frame_proposal29_%03d'%n,'check_union29_%03d'%n]
    docs=[];pins={}
    for tag in names:
        f=R/(tag+'.json');inputs=[f]
        if tag!=names[-1]:inputs.append(DIR/(tag+'.jsonl.gz'))
        pins[tag]=verify_storage(tag,inputs);docs.append(read(f))
    raw,prop,joined=docs
    assert joined['storage'][names[1]]==pins[names[1]] and joined['storage'][names[0]]==pins[names[0]]
    assert joined['proposed']==prop['trial']['conditional_population']
    assert prop['checkpoint_storage']==pins[names[0]] and prop['script']==sha(D/'frame_proposal29.py')
    decisions=lines(DIR/(names[1]+'.jsonl.gz'),prop['details_sha256'])
    assert len({x['page_id'] for x in decisions})==len(decisions)==236
    assert Counter(x['proposal'] for x in decisions)==prop['counter']
    earlier=read(R/'opening_roles29.json')
    prior=Counter({key(x):x['ordinary_with_event_difference'] for x in earlier['cells']})
    current=Counter(tuple(x['cell']) for x in decisions if x['proposal'] not in ('ordinary_version','redirect_version'))
    assert sum(prior.values())==265 and sum(current.values())==prop['pending']
    trial=prop['trial'];unknown=sum(v for k,v in current.items() if k[2]==-1)
    u=trial['unknown_heat_population'];other=trial['conditional_population']-u
    population=impacts(trial,current,prior)
    if n==92:assert raw['findings'].get('awaiting_volume',0)==0 and not prop['counter'].get('pending_volume')
    r=dict(n=n,inputs=pins,script=sha(D/'closing_review29.py'),sampling=sha(D/'sample_design.py'),
        checked=raw['checked'],original=prop['counter'],review=prop['pending'],by_heat=sorted([h,sum(v for k,v in current.items() if k[2]==h)] for h in range(-1,5)),
        conditional=dict(total=trial['conditional_population'],unknown=u,unknown_review=unknown,assigned=other,
            assigned_review=prop['pending']-unknown),sensitivity=population,
        later_throughput=speed(n,raw),integrated=False,draw_allowed=False,membership_changed=False,
        limits='Already signed volume prefix only. Counterfactual holds are not recommended exclusions. No pending member replaced. Completion windows are observational.')
    label='closing_review29_%03d'%n;out=R/(label+'.json')
    if write:save(out,encoded(r))
    assert out.read_bytes()==encoded(r)
    fs=[out,D/'closing_review29.py',D/'test_closing_review29.py']
    print(r['conditional'],[(k,x['reassigned']) for k,x in population.items()],r['later_throughput'])
    print(bundle(label,{p.name:p for p in fs},write,R/(label+'_storage.json')))
if __name__=='__main__':run(int(sys.argv[1]),sys.argv[2:]==['--publish'])
