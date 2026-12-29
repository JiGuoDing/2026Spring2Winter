"""Replay equal windows around the launch of read-ahead using primary signed proofs only."""
from base import D,R,P,sha
from history_resolve29 import CHECKS,PROGRESS,PLAN,PIN,read
from jan_ranges import save,encoded,digest
import sys,gzip
from datetime import datetime,timedelta
from collections import Counter
LOG=P/'logs/historyResolve29a.out'
WORK=P/'tail3108/supplement29'
OUT=R/'history_speed29.json'
DETAIL=WORK/'speed29.json.gz'
START=datetime.fromisoformat('2026-12-29 03:44:00+00:00')
END=START+timedelta(minutes=21)
def rows():
    assert sha(PLAN)==PIN
    meta=read(PROGRESS);jobs=read(PLAN)['jobs'];observations=[]
    helper=read(R/'history_ahead29_progress.json')['attempts']
    for b in LOG.read_text('utf8').splitlines():
        t,host,k,_,_,_=b.split(maxsplit=5)
        if datetime.fromisoformat(t)>=END:break
        job=jobs[int(k)-1];j=CHECKS/('%03d.json'%int(k))
        sig=sha(j);doc=read(j)
        assert sig==meta['proofs'][k] and int(k)==job['seq'] and host==job['host']
        assert sorted(v['page_id'] for v in doc['rows'])==job['pages']
        if k in helper:assert sig==helper[k]['proof']
        observations.append(dict(time=t,host=host,volume=int(k),compressed=job['bytes'],proof=sig,
            method=helper.get(k,{}).get('state','main'),targets=len(job['pages']),**doc['counts']))
    assert len(observations)==len({x['volume'] for x in observations})==40
    return observations

def measure(data,begin,end):
    selected=[x for x in data if begin<=datetime.fromisoformat(x['time'])<end]
    assert len(selected)==len({x['volume'] for x in selected})
    duration=(end-begin).total_seconds()
    assert duration>0
    amounts=dict(volumes=len(selected),**{k:sum(x[k] for x in selected) for k in ('revisions','xml_bytes','compressed','pages','targets')})
    return dict(start=begin.isoformat(),end_exclusive=end.isoformat(),minutes=duration/60,amounts=amounts,
        by_host=Counter(x['host'] for x in selected),method=Counter(x['method'] for x in selected),
        per_minute={k:round(v*60/duration,4) for k,v in amounts.items()})
def run(write):
    assert __debug__
    if write and not DETAIL.exists():save(DETAIL,gzip.compress(encoded(rows()),mtime=0))
    records=rows();assert DETAIL.read_bytes()==gzip.compress(encoded(records),mtime=0)
    windows={}
    for n in (10,12,15):
        t=timedelta(minutes=n)
        a=measure(records,START-t,START);b=measure(records,START,START+t)
        windows[str(n)]=dict(before=a,after=b,ratio={k:round(b['amounts'][k]/v,4) for k,v in a['amounts'].items()})
    steady=measure(records,START+timedelta(minutes=6),END)
    ratio={k:round(steady['amounts'][k]/v,4) for k,v in windows['15']['before']['amounts'].items()}
    obj=dict(plan=PIN,script=sha(D/'history_speed29.py'),rows=sha(DETAIL),launch=START.isoformat(),
        windows=windows,after_six_minutes=steady,ratio_after_six_minutes=ratio,
        limit='Observed primary completions, including in-flight volumes. Differing XML, compressed bytes, page densities and transfer queues. Not a causal benchmark. No sampling.')
    if write:save(OUT,encoded(obj))
    assert OUT.read_bytes()==encoded(obj)
    print(windows['15'],steady,ratio)
if __name__=='__main__':run(sys.argv[1:]==['--save'])
