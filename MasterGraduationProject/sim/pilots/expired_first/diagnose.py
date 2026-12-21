"""Read-only paired diagnostic. No decisions from this analysis feed the pilot."""
from collections import Counter
import sys
from .review import HERE, TEST_STREAMS, CASES, FULL, inputs, classify, getrows, digest, read

def diagnose(dest):
    for line in (dest / 'SHA256SUMS').read_text(encoding='utf8').splitlines():
        want, rel = line.split('  ')
        assert digest(dest / rel) == want
    for case in CASES:
        n, old, new = 0, 0., 0.
        transitions, notices, changes = Counter(), Counter(), Counter()
        for s in TEST_STREAMS:
            data, _ = inputs(s, 0)
            stem = dest / case / f'{s}_{FULL}'
            base = getrows(stem.with_suffix('.baseline.csv.gz'))
            test = getrows(stem.with_suffix('.csv.gz'))
            for x,y in zip(base,test,strict=True):
                assert x['req_id']==y['req_id']
                a,b = classify(x), classify(y)
                transitions[a,b] += 1
                if 'unsafe' not in (a,b):
                    n += 1
                    old += float(x['fg_ms'])
                    new += float(y['fg_ms'])
                if a!='unsafe' and b=='unsafe':
                    src,q = data[y['source']],data[y['req_id']]
                    notices[q['notices']-src['notices']] += 1
                for t,sign in ((x,-1),(y,1)):
                    if t['kind']!='miss':
                        changes[t['kind'], classify(t)] += sign
        print(case,n,old/n,new/n,100*(old-new)/old,transitions,notices,changes)

if __name__=='__main__':
    assert __debug__ and sys.argv[1].isalnum()
    diagnose(HERE/'runs'/sys.argv[1])
