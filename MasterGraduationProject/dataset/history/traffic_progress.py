"""Observe day-level prerequisites, without writing into any active source or cache."""
from base import *
import time
def check():
    spec=json.loads((R/'sampling_design.json').read_bytes())
    days=[r for r in rows(T/'results/calendar.csv') if spec['traffic_start']<=r['day_utc']<=spec['traffic_end_inclusive']]
    assert len({d['day_utc'] for d in days})==len(days)==60
    files=ready=verified=0;remaining=[]
    for d in days:
        assert d['view_assumed_release_utc']<=spec['snapshot']
        key=d['day_utc'].replace('-','')
        files+=int(source(d['view_file']).is_file())
        a=P/'views'/(key+'.json');b=P/'view_keys'/(key+'.json')
        if a.exists():
            v=json.loads(a.read_bytes())
            assert v['ready']==d['view_assumed_release_utc'] and v['input']==d['view_file']
            assert v['bytes']==a.with_suffix('.parquet').stat().st_size
            ready+=1
            if b.exists():
                j=json.loads(b.read_bytes())
                assert j['input_sha256']==v['sha256'] and j['rows']==v['rows'] and not j['repeated_keys']
                verified+=1
                continue
        remaining.append(key)
    info=dict(utc=now(),days=60,downloaded=files,parsed=ready,keys_checked=verified,
              unresolved=remaining,per_page_attribution_complete=False)
    js(R/'traffic_before_opening.json',info)
    print(now(),files,ready,verified,flush=True)
    return verified
if __name__=='__main__':
    for _ in range(576):
        if check()==60 or '--follow' not in sys.argv:break
        time.sleep(300)
