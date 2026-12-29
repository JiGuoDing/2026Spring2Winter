"""Follow detached tail disks and reconcile split pages. Never promote candidates or draw a sample."""
from collections import Counter, defaultdict
import gzip, json, sys, time, subprocess
from base import D,R,P,now,sha,js
from tail_stage import plan,verify_saved,HOME,save
from tail_join import audit,verify_local,request

SPLIT=R/'tail_split3108'
OUT=R/'tail_review3108.json'
EVIDENCE=P/'tail3108'/'evidence3108.json.gz'
NEEDS_SHA='55810082ba11c228eb1d317b170fd821c562dc4fd2824b66fd8d3a31ad76aebc'

def targets():
    assert sha(EVIDENCE)==NEEDS_SHA
    data=json.loads(gzip.decompress(EVIDENCE.read_bytes()))
    assert data['checkpoint']==3108 and data['inventory_sha256']==sha(R/'annual_archive_routes.csv')
    fields=data['fields']
    selected={}; review=set()
    for row in data['records']:
        r=dict(zip(fields,row))
        if r['pending']:
            assert r['no_xml'] and not r['review']
            selected[r['page_id']]=r['candidate_rev']
        else: review.add(r['page_id'])
    assert len(selected)==195312 and len(review)==3869 and not review.intersection(selected)
    return selected,review

def groups(items):
    main={r['file']:r for r in items if r['kind']!='revision_piece'}
    parts=defaultdict(list)
    for r in items:
        if r['kind']=='revision_piece':parts[r['lo']].append(r)
    assert len(main)==83 and len(parts)==61
    for page,rr in parts.items():
        root,={r['root'] for r in rr}
        host,={r['host'] for r in rr}
        if root in main:
            assert main[root]['host']==host
            key=main[root]['job']
        else:
            assert page==4848272 and host=='gpu05'
            key='p06'
        yield page,host,[key]+[r['job'] for r in rr]

def classify(expected,rows):
    if not rows:return 'absent'
    if len(rows)>1:return 'time_tie'
    x=rows[0]
    if x['rev']!=expected:return 'different_revision'
    if x['status']!='ok' or not x['digest']:return 'unreadable'
    if x['kind'] in ('direct','qualified'):return 'redirect'
    if x['kind']!='no_directive':return 'uncertain_directive'
    return 'same_revision_readable_no_directive'

def summarize_main(r,split,selected,review):
    """A split page never contributes a provisional main-only record."""
    matches=defaultdict(list)
    lo,hi=r['lo'],r['hi']
    wanted={i:v for i,v in selected.items() if lo<=i<=hi and i not in split}
    with gzip.open(HOME/(r['job']+'.tsv.gz'),'rt',encoding='utf8') as f:
        for line in f:
            p,rev,ts,parent,n,q,h,k=line.rstrip('\n').split('\t')
            p=int(p)
            if p in wanted:matches[p].append(dict(rev=int(rev),status=q,digest=h,kind=k))
    return dict(kind=r['kind'],targets=len(wanted),review_in_range=sum(lo<=i<=hi and i not in split for i in review),
                outcomes=dict(Counter(classify(v,matches[i]) for i,v in wanted.items())))

def load_split(page,host,jobs):
    path=SPLIT/(str(page)+'.json')
    if path.exists():
        x=json.loads(path.read_bytes())
        assert x['page']==page and x['host']==host and not x['integrated']
        assert [s['job'] for s in x['sources']]==jobs
        verify_local(request(page,host,jobs),x,P)
    else:
        for attempt in range(4):
            try:x=audit(page,host,jobs);break
            except (subprocess.TimeoutExpired,subprocess.CalledProcessError) as e:
                if attempt==3 or (isinstance(e,subprocess.CalledProcessError) and e.returncode!=255):raise
                time.sleep(18)
        assert not x['missing_local_proofs']
        save(path,json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2).encode())
    return x,sha(path)

def build_report(pins,verified,main,pages):
    counts=Counter(); out=defaultdict(Counter)
    for v in main.values():
        counts[v['kind']]+=1
        out[v['kind']].update(v['outcomes'])
    for item in pages.values():
        if item['candidate']:out['split_page'][item['opening']]+=1
    examined=sum(sum(x.values()) for x in out.values())
    assert examined<=156069
    complete=len(verified)==339 and len(pages)==61 and len(main)==83
    if complete:
        assert examined==156069 and sum(v['review_in_range'] for v in main.values())+sum(v['in_review'] for v in pages.values())==8
    return dict(utc=now(),pins=pins,verified=len(verified),expected=339,finished=complete,
        projection_only=True,integrated=False,draw_allowed=False,remaining_baseline=195312,
        reachable=156069,candidates_compared=examined,by_scope=out,range_counts=counts,
        split_count=len(pages),split_expected=61,split_state=Counter(v['status'] for v in pages.values()),
        split_flags=Counter(k for v in pages.values() for k in v['reasons']),
        main=main,split=pages,proofs=verified)

def run(follow):
    if not __debug__:raise RuntimeError("requires assertions")
    items=plan()
    placement=R/'tail_placement3108.json'
    specs=json.loads(placement.read_bytes())
    assert items==specs['items'] and all(sha(D/k)==v for k,v in specs['code'].items())
    selected,review=targets()
    clusters=list(groups(items))
    split={page for page,h,j in clusters}
    SPLIT.mkdir(exist_ok=True)
    verified={};main={};pages={}
    pins=dict(placement=sha(placement),page_evidence=NEEDS_SHA,
              code={k:sha(D/k) for k in ('tail_join.py','tail_review.py')})
    last=time.monotonic()
    while True:
        changed=False
        for r in items:
            job=r['job']
            path=HOME/(job+'.proof')
            if job in verified or not path.is_file():continue
            verify_saved(r)
            verified[job]=sha(path)
            if r['kind']!='revision_piece':
                main[job]=summarize_main(r,split,selected,review)
            changed=True
        for page,host,jobs in clusters:
            if page in pages or not all(j=='p06' or j in verified for j in jobs):continue
            x,h=load_split(page,host,jobs)
            pages[page]=dict(status=x['status'],reasons=x['reasons'],candidate=page in selected,
                opening=classify(selected[page],x['opening']) if page in selected else None,
                in_review=page in review,sha256=h)
            print(now(),'split',page,x['status'],x['reasons'],flush=True)
            changed=True
        if changed:
            report=build_report(pins,verified,main,pages)
            js(OUT,report)
            print(now(),'checked',len(verified),'split',len(pages),'compared',report['candidates_compared'],flush=True)
            if report['finished']:break
            last=time.monotonic()
        if not follow:break
        if time.monotonic()-last>1800:raise TimeoutError('no new proofs in 30 minutes')
        time.sleep(16)

if __name__=='__main__':
    import msvcrt
    with (HOME/'review.lock').open('a+b') as g:
        g.seek(0);msvcrt.locking(g.fileno(),msvcrt.LK_NBLCK,1)
        run(sys.argv[1:]==['--follow'])
