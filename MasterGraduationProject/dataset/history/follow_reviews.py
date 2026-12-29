"""Single supplemental worker. Defer membership to the existing through-300 writer."""
from audit_guarded import check,follow,get,R,js,time,retry
def extra(n):
    state=check(n)
    assert state['continuous']==n
    for kind in ('guarddelta','queues','blindspots'):
        if not (R/f'{kind}{n}.json').exists():retry(kind,f'{kind}{n}',n)
    rep=lambda k:get(f'{k}{n}')['report']
    delta=rep('guarddelta')
    assert delta['unchanged_survivors'] and delta['rows']==state['rows']
    assert rep('queues')['in_fixed']==rep('blindspots')['held']==state['fixed']['unresolved']
    assert rep('queues')['total']>=state['audit_queue']
    print('verified',n,delta['losses'],rep('queues')['total'],flush=True)
def main():
    for n in (276,300):
        for _ in range(1920):
            if get('guarded_status')['continuous']>=n:break
            time.sleep(20)
        else:raise TimeoutError(n)
        extra(n)
    if get('guarded_status')['continuous']<324:follow(324)
    extra(324)
if __name__=='__main__':main()
