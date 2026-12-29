"""Follow closed batches only. Never write eligibility or worker progress files."""
import sys,time
from run_held import R,retry,read,now
from audit_sample_coverage import projection
from follow_coverage import prior_batch,checkpoints as coverage_checkpoints
from run_evidence import QUEUE_WAIT_SECONDS

def wait_closed(path):
    for _ in range(QUEUE_WAIT_SECONDS//30 if prior_batch()>=1908 else 1440):
        if path.is_file():return
        time.sleep(30)
    raise TimeoutError(str(path))

def check_batch(n):
    wait_closed(R/f'xml{n}_months18_storage.json')
    tag=f'mergeaudit{n}'
    if not (R/(tag+'.json')).exists():retry('mergeaudit',tag,n)
    frame=read(R/f'xml{n}_months18.json')
    report=read(R/(tag+'.json'))['report']
    assert report['inputs']['new']==frame['opening_sha256']
    assert report['total']==frame['opening_ids']==report['preserved']+report['added']
    print(now(),'verified projection',n,report['total'],flush=True)
    wait_closed(R/f'review_status{n}.json')
    for stage in ('lifecross','logowners'):
        tag=stage+str(n)
        if not (R/(tag+'.json')).exists():retry(stage,tag,n)
    current=read(R/f'review_status{n}.json')
    previous=read(R/f'review_status{n-24}.json')
    cross=read(R/f'lifecross{n}.json')['report']
    owners=read(R/f'logowners{n}.json')['report']
    assert cross['tables']==owners['inputs']['tables']
    assert cross['fixed']==current['fixed_2348']['unresolved']
    assert previous['all_queues']+cross['entered']-cross['left']==current['all_queues']
    assert not (cross['eligibility_changed'] or owners['eligibility_changed'])
    result=projection(n)
    dest=R/f'sample_coverage{n}.json'
    if not dest.exists():
        from base import js
        js(dest,result)
    assert read(dest)==result
    print(now(),'checked',n,'fixed',cross['fixed'],'expected_missing',round(result['expected_missing']),flush=True)
def checkpoints():
    prior=prior_batch()
    return coverage_checkpoints(prior) if prior>=756 else range(612,757,24)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('opening checks require assertions')
    for n in checkpoints():
        check_batch(n)
