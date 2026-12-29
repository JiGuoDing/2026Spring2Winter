"""Observe signed 24-volume boundaries only. No permission to mutate or publish data."""
from base import R,D,now,sha
from batch_elapsed import main as timing
from dispute_trace_follow import run as follow_disputes
from release_space import detailed,physical_gate,load,ALLOCATIONS,LIMIT,TARGET
import sys,json,subprocess,time

def ready(n):
    return all((R/f'{k}{n}.json').exists() for k in ('review_status','lifecross','mergeaudit','sample_coverage'))

def summarize(n):
    assert __debug__ and n in range(756,1045,24) and ready(n)
    dest=R/f'history_checkpoint{n}.json'
    if dest.exists():
        old=load(dest.stem)
        assert all(sha(R/(k+'.json'))==v for k,v in old['pins'].items())
        return old
    timing(n)
    follow_disputes(n)
    observed,phase=detailed()
    footprint=physical_gate(observed)
    summary=load('review_status'+str(n))
    last=load('review_status'+str(n-24))
    changes=load('dispute_trace_follow'+str(n))
    assert changes['retained']+changes['left']==1809
    assert summary['continuous']==n and not summary['sample_drawn']
    assert summary['fixed_2348']['unresolved']==changes['retained']+changes['entered']
    assert summary['rows']==sum(summary['bodies'].values())
    fixed=observed['physical']-sum(v for k,v in phase['parts'].items() if k.split('/')[0] in ('inputs','shards'))
    rates=load('receipt_timing'+str(n))['batches'][-1]
    stats=dict(through=n,utc=now(),body_checked=summary['bodies']['text_checked'],
        body_delta=summary['bodies']['text_checked']-last['bodies']['text_checked'],
        unresolved=summary['fixed_2348']['unresolved'],all_queues=summary['all_queues'],
        left_since_732=changes['left'],entered_since_732=changes['entered'],
        elapsed=rates['seconds_between_receipts'],pre_dispatch=rates['seconds_pre_dispatch'],
        allocated=observed['physical'],host_bytes={h:x['bytes'] for h,x in observed['hosts'].items()},
        within_budget=footprint['within_budget'],within_balance=footprint['within_balance'],
        remaining_to_cap=LIMIT-observed['physical'],other_current=fixed,
        review_capacity=observed['physical']>TARGET or fixed>ALLOCATIONS['history_and_evidence'],
        release=False)
    pins={k+str(n):sha(R/(k+str(n)+'.json')) for k in
          ('review_status','lifecross','mergeaudit','sample_coverage','dispute_trace_follow','receipt_timing')}
    result=dict(stats=stats,script=sha(D/'follow_release_checks.py'),pins=pins,storage=observed)
    with dest.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    return result

def main():
    assert __debug__
    if sys.argv[1:]==['--follow']:
        for n in range(756,1045,24):
            deadline=time.monotonic()+12*3600
            while not ready(n):
                if time.monotonic()>deadline:raise TimeoutError(n)
                time.sleep(30)
            for attempt in range(4):
                try:
                    result=summarize(n)
                    print(now(),json.dumps(result['stats']),flush=True)
                    break
                except (subprocess.SubprocessError,FileNotFoundError,json.JSONDecodeError):
                    if attempt==3:raise
                    time.sleep(45)
    else:
        print(json.dumps(summarize(int(sys.argv[1]))['stats']))

if __name__=='__main__':main()
