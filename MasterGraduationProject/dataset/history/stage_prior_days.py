"""Upload only closed pre-cutoff daily partitions, with resumable transfer, no inferred missing days."""
from stage_partitions import verify_group,plan
from resume_rosters import transfer,read
from base import *
import time
def run():
    conf=read(R/'sampling_design.json')
    dates={x['day_utc'].replace('-',''):x for x in rows(T/'results/calendar.csv') if conf['traffic_start']<=x['day_utc']<=conf['traffic_end_inclusive']}
    assert len(dates)==60 and all(x['view_assumed_release_utc']<=conf['snapshot'] for x in dates.values())
    passed={}
    for _ in range(1440):
        ready=plan()
        for key,x in dates.items():
            label='daily_'+key
            if key in passed or label not in ready:continue
            meta=read(P/'views'/(key+'.json'))
            assert meta['ready']==x['view_assumed_release_utc'] and meta['input']==x['view_file']
            files=verify_group(label,ready[label])
            ack=transfer('gpu04',label,files)
            receipt=read(P/'logs'/('gpu04_'+label+'.json'))
            assert receipt['hashes']['phase2_20261225/partitions/joint/'+key+'.parquet']==read(P/'joint'/(key+'.json'))['sha256']
            passed[key]=dict(bytes=ack['bytes'],manifest=ack['manifest'],source=meta['sha256'],rows=meta['rows'],visits=meta['visits'])
            print(now(),key,ack['bytes'],flush=True)
        js(R/'prior_storage.json',dict(utc=now(),start=conf['traffic_start'],end=conf['traffic_end_inclusive'],
                expected=60,verified=len(passed),days=passed,missing=sorted(set(dates)-set(passed))))
        if len(passed)==60:break
        time.sleep(90)
if __name__=='__main__':run()
