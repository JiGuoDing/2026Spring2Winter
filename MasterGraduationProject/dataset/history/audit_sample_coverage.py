"""Check stratum capacity and expected coverage without reading IDs or sampling priorities."""
import csv, json, math, sys
from fractions import Fraction
from pathlib import Path
from collections import defaultdict

R = Path(__file__).resolve().parent/'results'

def projection(n):
    def load(key):
        return json.loads((R/(key+str(n)+'.json')).read_bytes())
    status = load('review_status')
    ref = load('childguard')['report']
    assert status['continuous']==n and not status['sample_drawn'] and not status['draw_allowed']
    assert status['combined_sha256']==ref['combined_sha256']
    with (R/status['preview_csv']).open(encoding='utf-8-sig',newline='') as f:
        grid = list(csv.reader(f))
    assert grid[0]==ref['columns']
    data = [[row[0],*map(int,row[1:])] for row in grid[1:]]
    assert data==ref['preview'] and len(data)==status['groups']==75
    assert len({tuple(x[:3]) for x in data})==len(data)
    assert sum(x[3] for x in data)==status['rows']
    assert sum(x[4] for x in data)==status['bodies']['text_checked']
    assert sum(x[-1] for x in data)==status['quota_sum']==1000000
    counts = defaultdict(lambda:[0,0,0,0,Fraction()])
    variance = Fraction()
    for recent,size,band,N,B,sensitive,visits,q in data:
        assert 0<=B<=N and 1<=q<=N and 0<=sensitive<=N and visits>=0
        expected = Fraction(q*B,N)
        if N>1:
            variance += Fraction(q*B*(N-B)*(N-q),N*N*(N-1))
        for k,z in enumerate([N,B,q,max(0,q-B),expected]):
            counts[band][k]+=z
    assert counts[-1][2]==status['heat_unassigned_preview']
    total = sum(x[4] for x in counts.values())
    assert math.isclose(float(total),status['expected_checked_if_uniform'],abs_tol=1e-6)
    return dict(checkpoint=n,combined_sha256=status['combined_sha256'],
        target=status['quota_sum'],strata=len(data),enough_in_count=sum(x[4]>=x[-1] for x in data),
        only_exactly_enough=sum(x[4]==x[-1] for x in data),
        capacity_deficit=sum(x[3] for x in counts.values()),
        expected_checked=float(total),expected_missing=float(status['quota_sum']-total),
        sd_if_independent_uniform_without_replacement=math.sqrt(variance),
        bands=[dict(heat=k,candidates=N,checked=B,quota=q,capacity_deficit=gap,
                    expected_missing=float(q-e)) for k,(N,B,q,gap,e) in sorted(counts.items())],
        sample_drawn=False,draw_allowed=False,assumption='fixed frame and quotas, uniform random sample within each stratum')

if __name__=='__main__':
    for key in sys.argv[1:]:
        n=int(key)
        result=projection(n)
        path=R/('sample_coverage'+str(n)+'.json')
        if not path.exists():
            with path.open('x',encoding='utf-8') as f:
                json.dump(result,f,indent=2)
        assert json.loads(path.read_bytes())==result
        print(n,result['enough_in_count'],result['capacity_deficit'],round(result['expected_missing']))
