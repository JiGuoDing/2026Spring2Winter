"""Two pinned full archives for checking late creations. Ordinary shards, same retention rules."""
from resume_body_jobs import *
from next_archives import fetch
def priority():
    assert '--run' not in sys.argv
    extend(229)
    for i,r in enumerate(choices(229)[:2],229):
        if (home/f'p{i}.proof').exists():
            verify(i)
            continue
        fetch.run([r])
        for attempt in range(12):
            try:
                key=f'p{i}'
                host='gpu04' if i%2 else 'gpu05'
                if (P/'logs'/(host+'_source_'+key+'.json')).exists():
                    state=recover(i)
                    if state is None:
                        time.sleep(40)
                        continue
                    if state!='absent':break
                process_one(i-1,r)
                verify(i)
                break
            except (subprocess.CalledProcessError,ConnectionError,TimeoutError) as ex:
                print(now(),i,str(ex)[:120],flush=True)
                time.sleep(30)
        else:raise TimeoutError(i)
    print(now(),'verified 229 and 230',flush=True)
if __name__=='__main__':priority()
