"""Wait for closed inputs and launch independent receipt-based audits once per version."""
from run_held import retry,read,R,P,now,time,sys
from health import workers
from stage_stubs import projection
def once():
    ready=P/'logs/gpu04_jan_stubs_projection.json'
    if (R/'jan_stubs_projection.json').exists() and not ready.exists() and not workers().get('stub_index'):
        projection(False)
    for n in (132,156):
        if not (R/f'xml{n}_months18_storage.json').exists():continue
        for kind in ['refresh','ancestry','activity','lineage','coverage']:
            if kind=='lineage' and not ready.exists():break
            label=kind+str(n)
            if not (R/(label+'.json')).exists():
                print(now(),label,flush=True)
                retry(kind,label,n)
    return (R/'coverage156.json').exists()
if __name__=='__main__':
    for _ in range(2880):
        if once() or '--once' in sys.argv:break
        time.sleep(60)
    else:raise TimeoutError('Inspect unfinished inputs')
