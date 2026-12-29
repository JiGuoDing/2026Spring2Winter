"""Bounded fallback for the 60 dated partitions after exhausted network retries.
No overlapping downloaders. Never continue after a content or checksum error."""
from health import workers
from base import *
import fetch,requests,time
def error(name):
    p=P/'logs'/(name+'.err')
    return p.read_text(encoding='utf-8',errors='replace').strip() if p.exists() else ''
def plan():
    spec=json.loads((R/'sampling_design.json').read_bytes())
    entries=[r for r in inventory() if r.get('source','').startswith('views-') and spec['traffic_start']<=r['day']<=spec['traffic_end_inclusive']]
    table={r['day'].replace('-',''):r for r in entries}
    assert len(table)==len(entries)==60 and all(r['file']=='pageviews-'+k+'-user.bz2' for k,r in table.items())
    return table
def downstream(table):
    for k,row in sorted(table.items()):
        name=row['file']
        if not source(name).is_file():continue
        if source(name).parent==P/'raw' and not (P/'raw'/(name+'.meta')).is_file():continue
        live=workers()
        if not (P/'views'/(k+'.json')).is_file():
            if live.get('importer') or not error('views2').endswith('RuntimeError: check traffic.err'):continue
            assert not any(path.exists() for path in [P/'tmp'/(k+'.tsv'),P/'views'/(k+'.partial'),P/'views'/(k+'.parquet')])
            from importer import pack
            pack(name)
        if not (P/'view_keys'/(k+'.json')).is_file():
            if live.get('check_keys') or not error('keys').endswith('RuntimeError: check views2.err'):continue
            from check_keys import check
            assert check(P/'views'/(k+'.json'))['repeated_keys']==0
        if not (P/'joint'/(k+'.json')).is_file():
            if live.get('cross') or not error('joint2').endswith('RuntimeError: check keys.err'):continue
            from cross import build
            build(k)
def main():
    table=plan()
    failures=0;idle=0
    deadline=time.monotonic()+36*3600
    while time.monotonic()<deadline:
        missing=[k for k in table if not (P/'joint'/(k+'.json')).exists()]
        if not missing:return
        live=workers()
        if len(live.get('standby_days',[]))!=1:raise RuntimeError('check standby ownership')
        if live.get('fetch') or not error('traffic'):
            time.sleep(150);continue
        log=(P/'logs'/'traffic.out').read_bytes()[-4096:].decode('utf8','replace')
        failed=error('traffic').splitlines()[-1]
        if not failed.startswith('RuntimeError: pageviews-') or not any(x in log for x in ('429 Client Error','timed out','Connection reset','502 Server','503 Server','504 Server')):
            raise RuntimeError('review upstream log before any retry')
        if not idle:
            print(now(),'network interruptions exhausted primary retries, cooling down',flush=True)
            idle=1;time.sleep(600);continue
        downstream(table)
        if live.get('traffic_early'):time.sleep(150);continue
        pending=sorted(k for k in missing if not source(table[k]['file']).exists())
        if not pending:time.sleep(120);continue
        k=pending[0]
        fresh=workers()
        if fresh.get('fetch') or fresh.get('traffic_early'):continue
        print(now(),'resuming',k,flush=True)
        try:
            fetch.get_one(table[k])
            failures=0
        except requests.RequestException as ex:
            if ex.response is not None and ex.response.status_code not in (429,500,502,503,504):raise
            failures+=1
            if failures>=8:raise
            time.sleep(min(3600,300*failures))
    raise TimeoutError('60-day fallback expired')
if __name__=='__main__':main()
