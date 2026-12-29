"""Resume from immutable receipts, then aggregate the continuous and expedited ranges exactly once."""
from run_held import retry,read,R,P,now,time,sys,js
from tie_sources import projection
def publish(n):
    if n>=252:
        for kind in ('refresh','ancestry','lineage','unlinked','timeline','superseded','paircheck','adjust','reframe','compareframe'):
            if not (R/f'{kind}{n}.json').exists():retry(kind,f'{kind}{n}',n)
    if not (R/f'ties{n}_sources.json').exists() or not (P/'expansion'/f'ties{n}.bin').exists():projection(n)
    for kind in ('adjudicate','integrate','postaudit'):
        if not (R/f'{kind}{n}.json').exists():retry(kind,f'{kind}{n}',n)
def main():
    n=int(sys.argv[1])
    assert n in [204,228,252]
    if n<252:
        publish(n)
        return
    from audit_identity import update
    for _ in range(1440):
        if (R/'xml252_months18_storage.json').exists():
            publish(n)
            update(n)
            return
        update(228)
        time.sleep(90)
    raise TimeoutError('projection or catalog not ready')
if __name__=='__main__':main()
