"""Reconcile the entire dated calendar without modifying closed partitions."""
from stage_partitions import verify_group,plan
from resume_rosters import transfer,read
from base import *
def main():
    calendar={x['day_utc'].replace('-',''):x for x in rows(T/'results/calendar.csv')}
    assert sorted(calendar)==[(date(2024,12,1)+timedelta(days=i)).strftime('%Y%m%d') for i in range(97)]
    labels=plan()
    days={}
    # Prioritize dates needed for the February rolling queries, then the rest.
    for key in sorted(calendar,key=lambda x:(not ('20250131'<=x<='20250208'),x)):
        label='daily_'+key
        x=calendar[key]
        meta=read(P/'views'/(key+'.json'))
        assert meta['input']==x['view_file'] and meta['ready']==x['view_assumed_release_utc']
        files=verify_group(label,labels[label])
        marker=P/'logs'/('gpu04_'+label+'.json')
        if not marker.exists():transfer('gpu04',label,files)
        rec=read(marker)
        assert rec['host']=='gpu04' and rec['hashes']=={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
        days[key]=dict(ready=meta['ready'],manifest=rec['manifest'],rows=meta['rows'],visits=meta['visits'],
            sha256=rec['hashes']['phase2_20261225/partitions/views/'+key+'.parquet'])
        state=dict(expected=97,days=days,verified=len(days),missing=sorted(set(calendar)-set(days)),calendar=sha(T/'results/calendar.csv'))
        js(R/'calendar_days_progress.json',state)
        print(now(),key,len(days),flush=True)
    dest=R/'calendar_days.json'
    if not dest.exists():js(dest,state)
    assert read(dest)==state
if __name__=='__main__':main()
