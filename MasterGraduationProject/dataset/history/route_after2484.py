"""Choose the next 26 full batches from the independent remainder, without a page draw."""
import json
import subprocess
from collections import Counter
from pathlib import PurePosixPath

from base import R, inventory, rows, sha
from land import ROOT, remote
from route_after1908 import load, pin, totals, classify, INVENTORY

BASELINE = PRIOR = 2484
END = 3108
CHECK = R/'history_checkpoint2484.json'
ROUTES = R/'route_coverage2484.json'
TAIL = R/'independent_after3108.json'
PREVIOUS = R/'independent_after2484.json'
SIGNATURE = '91a2072a59ab1e1f5a0e101b6604683ffb1a455686b3c00e960508a8db1c22a1'


def prior_inputs():
    """Validate the closed checkpoint chain, the old allocation and the complete file partition."""
    assert sha(CHECK)==SIGNATURE
    for n in range(BASELINE,1908,-24):
        report=load(R/f'history_checkpoint{n}.json')
        assert report['stats']['through']==n and not report['stats']['release']
        assert all(sha(R/(name+'.json'))==digest for name,digest in report['pins'].items())
    status=load(R/'body_queue2484.json')
    assert status['verified']==status['integrated_through']==BASELINE
    assert not status['awaiting_review'] and not status['additional']
    assert all(x['stored'] and not x['open_errors'] for x in status['batches'].values())
    review=load(R/'review_status2484.json')
    assert review['continuous']==BASELINE and not (review['sample_drawn'] or review['draw_allowed'])
    assert [x['host'] for x in load(R/'xml2484_months18_storage.json')]==['gpu04','gpu05','gpu04']
    old=load(R/'route_coverage1428.json')
    previous=load(PREVIOUS)
    assert sha(PREVIOUS)==old['tail_sha256']
    assert previous['inventory_sha256']==old['inventory_sha256']==sha(INVENTORY)
    assert previous['after']==BASELINE and not previous['reserved']
    started=load(R/'queue_start2484.json')
    placement=load(R/'placement_1909_2484.json')
    assert placement['routes_sha256']==sha(R/'route_coverage1428.json')
    for first in range(1909,2485,24):
        path=R/f'ranges_{first}_{first+23}.json'
        assert sha(path)==started['signatures']['results/'+path.name]
        batch=load(path)
        assert len(batch)==24
        for n,x in enumerate(batch,first):
            assert x==dict(placement['jobs'][f'p{n}'],job=f'p{n}')
    universe=rows(INVENTORY)
    assert Counter(x['kind'] for x in universe)=={'range':3193,'revision_piece':256}
    assert len({x['file'] for x in universe})==len(universe)
    official={x['file']:x for x in inventory() if x.get('kind')=='text'}
    cat=load(R/'catalog_xml2484_months18.json')
    split={int(x['start_page']) for x in universe if x['kind']=='revision_piece'}
    assert split==set(cat['revision_pieces_pending']) and len(split)==61
    stored={x['file']:x for x in cat['routes']}
    assert len(stored)==len(cat['routes'])==BASELINE+2
    intervals=[]
    for src in universe:
        if src['kind']!='range':
            continue
        name=src['file']
        lo,hi=int(src['start_page']),int(src['end_page'])
        obj=dict(file=name,sha256=src['sha256'],size=int(src['source_bytes']),lo=lo,hi=hi)
        assert (official[name]['official_sha256'],int(official[name]['bytes']))==(obj['sha256'],obj['size'])
        if name in stored:
            r=stored[name]
            assert (r['lo'],r['hi'],r['source_sha256'])==(lo,hi,obj['sha256'])
            key=PurePosixPath(r['directory']).name
            if key in placement['jobs']:
                assert placement['jobs'][key]==dict(file=name,host=r['host'],bytes=obj['size'],sha256=obj['sha256'])
            kind='stored'
        elif any(lo<=pid<=hi for pid in split):
            kind='overlap'
        else:
            kind='independent'
        intervals.append(dict(obj,kind=kind))
    intervals.sort(key=lambda r:r['lo'])
    assert all(a['hi']<b['lo'] for a,b in zip(intervals,intervals[1:]))
    assert Counter(x['kind'] for x in intervals)==dict(stored=2486,independent=649,overlap=58)
    for kind,old_name in [('independent','independent'),('overlap','excluded_overlap')]:
        def identity(x):
            return tuple(x[k] for k in ('file','lo','hi','size','sha256'))
        assert {identity(x) for x in intervals if x['kind']==kind}=={identity(x) for x in previous[old_name]}
    return review,intervals


def count_needs(review, intervals):
    """Two independent joins over the signed frame and the complete disjoint interval inventory."""
    source=[(x['lo'],x['hi'],i) for i,x in enumerate(intervals)]
    program=f"""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
assert digest(Path('childguard2484/combined.parquet'))=={review['combined_sha256']!r}
assert digest(Path('exclusion2484/todo_safe.parquet'))=={review['todo_sha256']!r}
c=duckdb.connect(config={{'threads':2,'memory_limit':'4GB','temp_directory':''}})
c.execute('create temp table ranges(lo bigint,hi bigint,idx int)')
c.executemany('insert into ranges values (?,?,?)',{source!r})
c.execute('''create temp table needs as
 select page_id,1 pending,0 review from 'childguard2484/combined.parquet' where body='not_covered'
 union all select page_id,0,1 from 'exclusion2484/todo_safe.parquet' ''')
assert c.execute('select count(*)=count(distinct page_id) from needs').fetchone()==(True,)
q=c.execute('''select case when page_id<=hi then idx else -1 end as bucket,sum(pending),sum(review)
 from needs asof left join ranges on page_id>=lo group by 1 order by 1''').fetchall()
alternate=c.execute('''select coalesce(idx,-1) as bucket,sum(pending),sum(review)
 from needs left join ranges on page_id between lo and hi group by 1 order by 1''').fetchall()
assert q==alternate
print(json.dumps(q))"""
    response=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
                    input=program.encode(),stdout=subprocess.PIPE,timeout=180)
    return json.loads(response.stdout)


def select(items):
    """Apply the prior priority and grid rule. Empty intervals remain in the unnumbered tail."""
    pool={x['file']:x for x in items if x['pending'] or x['review']}
    if len(pool)<END-PRIOR:
        raise ValueError('too few independent archives with current evidence needs')
    selected=[]
    for _ in range(PRIOR,END,24):
        for reason,count in [('pending',12),('review',8),('grid',4)]:
            if reason=='grid':
                grid=sorted(pool.values(),key=lambda x:x['lo'])
                chosen=[grid[(2*j+1)*len(grid)//(2*count)] for j in range(count)]
            else:
                chosen=sorted(pool.values(),key=lambda x:(-x[reason],-x['pending'],x['lo']))[:count]
            for x in chosen:
                pool.pop(x['file'])
                selected.append(dict({key:x[key] for key in ('file','sha256','size','pending','review','lo')},
                                     reason=reason))
    names={x['file'] for x in selected}
    assert len(names)==len(selected)==END-PRIOR
    return selected, [x for x in items if x['file'] not in names]


def plan():
    review,intervals=prior_inputs()
    counts=count_needs(review,intervals)
    marked=classify(review,intervals,counts)
    def group(kind):
        return [{k:v for k,v in x.items() if k!='kind'} for x in marked if x['kind']==kind]
    independent,overlap=group('independent'),group('overlap')
    selected,tail=select(independent)
    assert len(tail)==25
    audit={kind:totals(group(kind)) for kind in ('stored','independent','overlap')}
    audit['outside_ranges']=next((dict(pending=p,review=r) for i,p,r in counts if i==-1),
                                 dict(pending=0,review=0))
    assert sum(x['pending'] for x in audit.values())==review['bodies']['not_covered']
    assert sum(x['review'] for x in audit.values())==review['all_queues']
    common=dict(frame=review['combined_sha256'],queue=review['todo_sha256'],baseline=BASELINE,
                checkpoint_sha256=sha(CHECK),previous_tail_sha256=sha(PREVIOUS),inventory_sha256=sha(INVENTORY),
                uses_activity=False,membership_changed=False,draw_allowed=False)
    route=dict(common,reserved_through=PRIOR,first=PRIOR+1,last=END,reservation_sha256=[],
               totals=totals(selected),selected=selected)
    rest=dict(common,after=END,reserved=False,independent=tail,totals=totals(tail),excluded_overlap=overlap,
              zero_intersection_files=[x['file'] for x in tail if not(x['pending'] or x['review'])],
              counts_by_status=audit)
    return route,rest


if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('assertions required')
    route,rest=plan()
    pin(TAIL,rest)
    pin(ROUTES,dict(route,tail_sha256=sha(TAIL)))
    print(route['totals'],rest['totals'],rest['counts_by_status'],len(rest['zero_intersection_files']))
    print(sha(ROUTES),sha(TAIL))
