"""Record completion and gaps. Do not modify earlier releases or silently retry data failures."""
from base import *
import time,psutil
from catalog import freeze
from verify import run
def status():
    traffic=sorted((P/'views').glob('*.json'))
    counts=[json.loads(p.read_bytes()) for p in traffic]
    earlier=sorted((P/'earlier').glob('*.json'))
    expected={x['view_file'] for x in rows(T/'results/calendar.csv')}
    done={x['input'] for x in counts}
    assert done<=expected and len(done)==len(traffic)
    incoming=[dict(name=f.name,bytes=f.stat().st_size) for f in (P/'raw').glob('*.incomplete') if f.exists()]
    return dict(utc=now(),checked_view_days=len(done),expected_view_days=len(expected),
                acquired_view_days=sum(source(n).exists() for n in expected),
                view_rows=sum(x['rows'] for x in counts),visits=sum(x['visits'] for x in counts),
                earlier_months=len(earlier),expected_earlier_months=287,partial=incoming,
                full_days_verified=(R/'full_days_verified.json').exists(),free_GB=round(shutil.disk_usage(P).free/1e9,2))
def main():
    if len(sys.argv)==1:
        print(json.dumps(status(),indent=2))
        return
    pids=dict(zip(['fetch','importer','backfill'],map(int,sys.argv[1:]),strict=True))
    workers={k:psutil.Process(v) for k,v in pids.items() if v and psutil.pid_exists(v)}
    while True:
        try:state=status()
        except FileNotFoundError:
            time.sleep(2)
            continue
        live=[k for k,p in workers.items() if p.is_running()]
        state['live']=live
        need=[]
        if state['acquired_view_days']<97:need.append('fetch')
        if state['checked_view_days']<97:need.append('importer')
        if state['earlier_months']<287:need.append('backfill')
        state['stopped_before_completion']=sorted(set(need)-set(live))
        js(R/'progress.json',state)
        print(state,flush=True)
        if state['checked_view_days']==97 and not state['full_days_verified']:
            if not (P/'db/full_days.duckdb').exists():freeze('full_days')
            run('full_days')
            continue
        if not set(need).intersection(live):return
        time.sleep(90)
if __name__=='__main__':main()
