"""Pin 24 batches after 1908. Preserve all independent ranges, including zero intersections."""
from collections import Counter
from pathlib import Path
import json
import subprocess
from base import R, rows, sha
from land import ROOT, remote

BASELINE, PRIOR, END = 1428, 1908, 2484
INVENTORY = R / 'annual_archive_routes.csv'
ROUTES = R / 'route_coverage1428.json'
TAIL = R / 'independent_after2484.json'
CHECK = R / 'history_checkpoint1428.json'
OLD_PLACEMENT = R / 'placement_1333_1908.json'
OLD_SHA = '412446493e2b8a8801501d97e3cce2ffe6eab9bd7fe4031a54b9ca7be63d9d9b'


def load(path):
    return json.loads(path.read_bytes())


def pin(path, obj):
    if not path.exists():
        with path.open('x', encoding='utf8', newline='\n') as f:
            json.dump(obj, f, indent=2)
            f.write('\n')
    if load(path) != obj:
        raise ValueError(f'conflict with existing reservation: {path.name}')


def prior_inputs():
    """Check every prior identity against the signed catalogue or its host reservation."""
    checkpoint = load(CHECK)
    assert checkpoint['stats']['through'] == BASELINE and not checkpoint['stats']['release']
    assert all(sha(R/(name+'.json')) == digest for name,digest in checkpoint['pins'].items())
    review = load(R/'review_status1428.json')
    assert review['continuous'] == BASELINE and not (review['draw_allowed'] or review['sample_drawn'])
    catalog = load(R/'catalog_xml1428_months18.json')
    assert [x['host'] for x in load(R/'xml1428_months18_storage.json')] == ['gpu04','gpu05','gpu04']
    assert sha(OLD_PLACEMENT) == OLD_SHA
    old = load(OLD_PLACEMENT)
    assert old['routes_sha256'] == sha(R/'route_coverage1332.json')
    assert load(R/'route_coverage1332.json')['inventory_sha256'] == sha(INVENTORY)
    universe = rows(INVENTORY)
    index = {x['file']:x for x in universe}
    assert len(index) == len(universe) == 3449
    assert Counter(x['kind'] for x in universe) == {'range':3193, 'revision_piece':256}
    taken = set()
    for x in catalog['routes']:
        y = index[x['file']]
        assert (x['lo'], x['hi'], x['source_sha256']) == (int(y['start_page']),int(y['end_page']),y['sha256'])
        assert y['kind'] == 'range' and x['file'] not in taken
        taken.add(x['file'])
    assert len(taken) == BASELINE + 2
    pins = []
    for first in range(BASELINE+1, PRIOR, 24):
        path = R/f'ranges_{first}_{first+23}.json'
        pins.append(sha(path))
        batch = load(path)
        assert len(batch) == 24
        for n, x in enumerate(batch, first):
            key = f'p{n}'
            assert x == dict(old['jobs'][key], job=key) and x['file'] not in taken
            y = index[x['file']]
            assert (x['bytes'],x['sha256'],y['kind']) == (int(y['source_bytes']),y['sha256'],'range')
            taken.add(x['file'])
    assert len(taken)==PRIOR+2 and len(pins)==20
    pieces = {int(x['start_page']) for x in universe if x['kind']=='revision_piece'}
    assert pieces == set(catalog['revision_pieces_pending']) and len(pieces)==61
    remaining, overlapping = [], []
    for x in universe:
        if x['kind']!='range' or x['file'] in taken:
            continue
        lo,hi = int(x['start_page']),int(x['end_page'])
        item = dict(file=x['file'],sha256=x['sha256'],size=int(x['source_bytes']),lo=lo,hi=hi)
        dest = overlapping if any(lo<=p<=hi for p in pieces) else remaining
        dest.append(item)
    remaining.sort(key=lambda x:x['lo'])
    assert len(remaining)==1225 and len(overlapping)==58
    assert all(x['hi']<y['lo'] for x,y in zip(remaining,remaining[1:]))
    return review,pins,remaining,overlapping


def count_needs(review, candidates):
    """A read-only connection. Report unmatched ids separately to reconcile both populations."""
    intervals = [(x['lo'],x['hi'],i) for i,x in enumerate(candidates)]
    program = f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
assert digest(Path('childguard1428/combined.parquet'))=={review['combined_sha256']!r}
assert digest(Path('exclusion1428/todo_safe.parquet'))=={review['todo_sha256']!r}
c=duckdb.connect(config={{'threads':2,'memory_limit':'4GB','temp_directory':''}})
c.execute('create temp table ranges(lo bigint, hi bigint, idx int)')
c.executemany('insert into ranges values (?,?,?)',{intervals!r})
q=c.execute('''with needs as (
  select page_id,1 pending,0 review from 'childguard1428/combined.parquet' where body='not_covered'
  union all select page_id,0,1 from 'exclusion1428/todo_safe.parquet')
select case when page_id<=hi then idx else -1 end as bucket,sum(pending),sum(review)
from needs asof left join ranges on page_id>=lo group by 1 order by 1''').fetchall()
print(json.dumps(q))"""
    data = remote('gpu04', f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
                  input=program.encode(), stdout=subprocess.PIPE, timeout=180).stdout
    return json.loads(data)


def classify(review, candidates, counts):
    pending = review['bodies']['not_covered']
    assert sum(p for _,p,r in counts)==pending and sum(r for _,p,r in counts)==review['all_queues']
    by_id = {i:(p,r) for i,p,r in counts}
    assert len(by_id)==len(counts) and all(-1<=i<len(candidates) and p>=0 and r>=0 for i,p,r in counts)
    items = []
    for i,x in enumerate(candidates):
        p,r = by_id.get(i,(0,0))
        items.append(dict(x,pending=p,review=r))
    return items


def select(items):
    """Use the established 12/8/4 rule on every range intersecting a current need."""
    pool = {x['file']:x for x in items if x['pending'] or x['review']}
    if len(pool)<END-PRIOR:
        raise ValueError('fewer matching ranges than the planned batches')
    chosen = []
    for _ in range(PRIOR,END,24):
        for key,amount in [('pending',12),('review',8),('grid',4)]:
            if key=='grid':
                grid = sorted(pool.values(),key=lambda x:x['lo'])
                order = [grid[(2*j+1)*len(grid)//(2*amount)] for j in range(amount)]
            else:
                order = sorted(pool.values(), key=lambda x:(-x[key],-x['pending'],x['lo']))[:amount]
            for x in order:
                pool.pop(x['file'])
                chosen.append(dict({k:v for k,v in x.items() if k!='hi'},reason=key))
    names = {x['file'] for x in chosen}
    tail = [x for x in items if x['file'] not in names]
    assert len(chosen)==len(names)==END-PRIOR and len(chosen)+len(tail)==len(items)
    return chosen,tail


def totals(group):
    return {k:sum(x[k] for x in group) for k in ('size','pending','review')}


def plan():
    review,pins,remaining,overlaps = prior_inputs()
    items = classify(review,remaining,count_needs(review,remaining))
    chosen,tail = select(items)
    zero = [x['file'] for x in tail if not (x['pending'] or x['review'])]
    common = dict(frame=review['combined_sha256'],queue=review['todo_sha256'],
                  inventory_sha256=sha(INVENTORY),checkpoint_sha256=sha(CHECK),
                  membership_changed=False,uses_activity=False,draw_allowed=False,baseline=BASELINE)
    rest = dict(common,after=END,reserved=False,independent=tail,totals=totals(tail),
                zero_intersection_files=zero,excluded_overlap=overlaps)
    route = dict(common,reserved_through=PRIOR,first=PRIOR+1,last=END,reservation_sha256=pins,
                 totals=totals(chosen),selected=chosen)
    return route,rest


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    route,rest = plan()
    pin(TAIL,rest)
    pin(ROUTES,dict(route,tail_sha256=sha(TAIL)))
    print('selected',route['totals'],'tail',rest['totals'],'zero',len(rest['zero_intersection_files']))
    print(sha(ROUTES),sha(TAIL))
