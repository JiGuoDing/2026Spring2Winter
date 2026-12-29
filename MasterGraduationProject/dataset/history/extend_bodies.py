"""Next 24 archives only. Fixed grid across remaining ranges, no eligibility or performance filter."""
from next_archives import process_one,prepare_input,fetch,ThreadPoolExecutor
from store_coverage import group,read,wait_file
from body_checkpoint import *
import subprocess,threading,re
from concurrent.futures import wait,FIRST_COMPLETED
from placement import host_for
from base import source

def worker_capacity(cpus,load,mem_bytes):
    # Each low-priority decoder uses one CPU. Account for other workloads
    # before assigning a batch. Never use more than one fifth of a large node.
    if cpus>=60 and load<=cpus*.35 and mem_bytes>=64*10**9:return 12
    if cpus>=32 and load<=cpus*.5 and mem_bytes>=32*10**9:return 6
    if load>cpus*.75 or mem_bytes<16*10**9:return 1
    return min(4,max(1,cpus//5))

def available_workers():
    code="""import os,json
m=next(line.split()[1] for line in open('/proc/meminfo') if line.startswith('MemAvailable:'))
print(json.dumps([len(os.sched_getaffinity(0)),os.getloadavg()[0],int(m)*1024]))
"""
    limits=[]
    for h in ('gpu04','gpu05'):
        result=remote(h,'python3 -B -',input=code.encode(),stdout=subprocess.PIPE,timeout=75)
        sample=json.loads(result.stdout)
        limits.append(worker_capacity(*sample))
        print(now(),'headroom',h,sample,limits[-1],flush=True)
    return min(limits)

def dispatch_by_host(plan,handle,workers_per_host=2,on_result=None):
    """Bound per-host concurrency and perform all receipt updates on the caller thread."""
    if type(workers_per_host) is not int or not 1<=workers_per_host<=12:raise ValueError('capacity')
    queues={'gpu04':[],'gpu05':[]}
    seen=set()
    for ref in plan:
        job=ref.get('job')
        if not isinstance(job,str) or not re.fullmatch(r'p[1-9][0-9]{1,3}',job) or int(job[1:])>3108 or job in seen:raise ValueError('job')
        if ref.get('host') not in queues:raise ValueError('host')
        seen.add(job)
        queues[ref['host']].append(ref)
    passed,failed,pending={},{},{}
    def submit(host):
        if queues[host] and len(failed)<2:
            ref=queues[host].pop(0)
            pending[pool.submit(handle,ref)]=ref
    with ThreadPoolExecutor(max_workers=2*workers_per_host) as pool:
        for _ in range(workers_per_host):
            for host in queues:submit(host)
        while pending:
            done,_=wait(pending,return_when=FIRST_COMPLETED)
            available=[]
            for future in done:
                ref=pending.pop(future)
                job=ref['job']
                try:passed[job]=future.result()
                except Exception as ex:failed[job]=f'{type(ex).__name__}: {ex}'[:190]
                if on_result:on_result(passed,failed)
                available.append(ref['host'])
            for host in available:submit(host)
    return passed,failed

def prefetch_next(start,stop,stage=False):
    # The parent process waits for this whole child. Adjacent queue owners
    # own their first input batch. Never launch a competing writer there.
    if not (637<=start<3085 and start not in (733,877,1021,1309,1885,2461)):return
    _prepare_following_inputs(start,stop,stage)

def prepare_first_1909():
    """Only the new queue owner may prepare this batch, after old downloads end."""
    if not ((R/'ranges_1885_1908_progress.json').is_file() or
            (R/'xml1908_months18_storage.json').is_file()):
        raise RuntimeError('1908 inputs not ready')
    # A partially attempted dispatch is recovered by its ordinary single owner.
    if (R/'ranges_1909_1932_progress.json').exists() or (R/'xml1932_months18_storage.json').exists():
        return
    _prepare_following_inputs(1885,threading.Event(),True)

def prepare_first_2485():
    """The new route is based on a completed review. Require it before any download."""
    if not (R/'history_checkpoint2484.json').is_file() or len(read(R/'xml2484_months18_storage.json'))!=3:
        raise RuntimeError('2484 review or catalog not ready')
    if (R/'ranges_2485_2508_progress.json').exists() or (R/'xml2508_months18_storage.json').exists():
        return
    _prepare_following_inputs(2461,threading.Event(),True)

def ensure_batch_space(future):
    # Reserve the whole missing input batch before its two HTTP lanes begin.
    # Count partial files as entirely missing. Never rely on reclaimed space.
    missing=sum(int(r['bytes']) for r in future if not source(r['file']).is_file())
    ensure_space(230+(missing+10**9-1)//10**9)

def _prepare_following_inputs(start,stop,stage):
    first=start+24
    future=choices(first)
    pinned=read(R/f'ranges_{first}_{first+23}.json')
    assert len(future)==len(pinned)==24
    for i,(r,ref) in enumerate(zip(future,pinned),first):
        assert (ref['file'],ref['sha256'],ref['bytes'],ref['job'])==(r['file'],r['official_sha256'],int(r['bytes']),f'p{i}')
        assert ref['host']==host_for(i,r['official_sha256'])
    assert len(set(r['file'] for r in future))==24
    if first>=2485:ensure_batch_space(future)
    def stage_file(i):
        # Finish this host's current uploads first. The parent waits for
        # this process to return before starting the next batch.
        ref=pinned[i]
        host=ref['host']
        deadline=time.monotonic()+900
        for job in current:
            if job['host']!=host:continue
            marker=P/'logs'/(host+'_source_'+job['job']+'.json')
            while not marker.is_file():
                if time.monotonic()>=deadline:raise TimeoutError('current uploader not ready')
                if stop.wait(1):return
        if stop.is_set():return
        m=prepare_input(first+i-1,future[i])
        assert all(m[k]==ref[k] for k in ('job','host','file','sha256','bytes'))
        print(now(),'prepared input',host,m['job'],flush=True)
    # Assign only the download order. Keep the pinned index for host placement,
    # receipt checks and uploads, even when a slower download finishes last.
    priority=iter(sorted(range(24),key=lambda i:-pinned[i]['bytes']))
    claim=threading.Lock()
    def indices(lane):
        if start<757:
            yield from range(lane,24,2)
            return
        while not stop.is_set():
            with claim:
                i=next(priority,None)
            if i is None:return
            yield i
    def fetch_lane(lane):
        try:
            for i in indices(lane):
                if stop.is_set():return
                ensure_space(230)
                fetch.get_one(future[i],stop=stop)
                if stage and not stop.is_set():
                    uploads[i]=stagers[pinned[i]['host']].submit(stage_file,i)
                    uploads[i].add_done_callback(lambda task:stop.set() if task.exception() is not None else None)
        except Exception:
            stop.set()
            raise
    # Two independent HTTP ranges across distinct files, below the site's per-IP cap.
    current=read(R/f'ranges_{start}_{start+23}.json') if stage else []
    uploads=[None]*24
    with ThreadPoolExecutor(max_workers=1) as left,ThreadPoolExecutor(max_workers=1) as right,ThreadPoolExecutor(max_workers=2) as pool:
        stagers={'gpu04':left,'gpu05':right}
        tasks=[pool.submit(fetch_lane,j) for j in range(2)]
        for task in tasks:task.result()
        for task in uploads:
            if task is None:continue
            try:task.result()
            except Exception:
                stop.set()
                raise
def choices(start=61):
    assert start in range(61,3086,24)
    catalog=read(R/'catalog_xml36_months15.json')
    existing={x['file'] for x in catalog['routes']}|{x['file'] for x in read(R/'more_ranges.json')}
    assert len(existing)==62
    for first in range(61,start,24):
        previous=read(R/f'ranges_{first:03}_{first+23:03}.json')
        assert [x['job'] for x in previous]==[f'p{i:02}' for i in range(first,first+24)]
        existing.update(x['file'] for x in previous)
        assert len(existing)==first+25
    pieces=catalog['revision_pieces_pending']
    grid=[r for r in rows(R/'annual_archive_routes.csv') if r['kind']=='range' and r['file'] not in existing
          and not any(int(r['start_page'])<=pid<=int(r['end_page']) for pid in pieces)]
    official={r['file']:r for r in inventory() if r.get('kind')=='text'}
    if start>=325:
        baseline,offset=next((anchor,lo) for anchor,lo in (
            (2484,2485),(1428,1909),(1332,1333),(876,1045),(660,901),
            (612,757),(540,613),(420,469),(324,325)) if start>=lo)
        report=read(R/f'route_coverage{baseline}.json')
        frame=read(R/f'review_status{baseline}.json')
        if baseline>=420:
            last={2484:3108,1428:2484,1332:1908,876:1332}.get(baseline,offset+143)
            assert (report['baseline'],report['reserved_through'],report['first'],report['last'])==(baseline,offset-1,offset,last)
            assert report['reservation_sha256']==[sha(R/f'ranges_{i}_{i+23}.json') for i in range(baseline+1,offset,24)]
        assert report['frame']==frame['combined_sha256'] and report['queue']==frame['todo_sha256']
        assert report['inventory_sha256']==sha(R/'annual_archive_routes.csv')
        targets=report['selected'][start-offset:start-offset+24]
        eligible={r['file'] for r in grid}
        assert len(targets)==len({r['file'] for r in targets})==24
        assert all(r['file'] in eligible and official[r['file']]['official_sha256']==r['sha256'] for r in targets)
        if start>=1909:
            assert len(report['selected'])==last-offset+1
            assert report['checkpoint_sha256']==sha(R/f'history_checkpoint{baseline}.json')
            assert report['tail_sha256']==sha(R/f'independent_after{last}.json')
            assert all(int(official[r['file']]['bytes'])==r['size'] for r in targets)
            if start>=2485:assert report['previous_tail_sha256']==sha(R/'independent_after2484.json')
        return [official[r['file']] for r in targets]
    if start in (277,301):
        if start==301:
            report=read(R/'route_chain252.json')
            assert report['chain_sha256']==read(R/'chainaudit252.json')['report']['sha256']
            assert not report['uses_first_edit'] and not report['uses_heat']
        else:
            report=read(R/'route_guarded228.json')
            assert report['inputs']['combined']==read(R/'childguard228.json')['report']['combined_sha256']
        assert report['inventory_sha256']==sha(R/'annual_archive_routes.csv')
        eligible={r['file'] for r in grid}
        targets=report['selected']
        assert len(targets)==len({x['file'] for x in targets})==24
        assert all(x['file'] in eligible and official[x['file']]['official_sha256']==x['sha256'] for x in targets)
        return [official[x['file']] for x in targets]
    if start==253:
        # Prioritize evidence gaps in already established page ranges, without consulting hits or heat.
        report=read(R/'route_unresolved228.json')
        assert report['queue_sha256']==sha(R/'ranges_229_252.json')
        assert report['inventory_sha256']==sha(R/'annual_archive_routes.csv')
        eligible={r['file'] for r in grid if int(r['end_page'])<78844483}
        targets=[x for x in report['ranked'] if x['file'] in eligible][:24]
        assert len({x['file'] for x in targets})==24
        assert all(official[x['file']]['official_sha256']==x['sha256'] for x in targets)
        return [official[x['file']] for x in targets]
    # Prioritize the two adjacent ranges around late-January births, then resume the grid.
    head=[]
    if start==229:
        for lo in (78936099,78844483):
            hit,=[r for r in grid if int(r['start_page'])==lo]
            head.append(official[hit['file']])
            grid.remove(hit)
    count=24-len(head)
    chosen=head+[official[grid[(2*i+1)*len(grid)//(2*count)]['file']] for i in range(count)]
    assert len({r['file'] for r in chosen})==24
    return chosen
def committed_routes(end):
    """Verify the prior catalog against both upload receipts before dispatch.
    The checkpoint still performs the full input and opening-file hash pass.
    """
    name=f'xml{end}_months18'
    paths=[R/('catalog_'+name+'.json'),R/(name+'.json')]
    storage=read(R/(name+'_storage.json'))
    assert [r['host'] for r in storage]==['gpu04','gpu05','gpu04']
    wanted={'phase2_20261225/routing/'+x.name:sha(x) for x in paths}
    for summary in storage[:2]:
        ack=read(P/'logs'/(summary['host']+'_'+name+'_catalog.json'))
        assert all(ack[k]==v for k,v in summary.items()) and ack['hashes']==wanted
    meta=read(paths[1])
    assert meta['archive_count']==end and meta['routed']==end+2
    evidence=read(P/'logs'/('gpu04_'+name+'_evidence.json'))
    assert all(evidence[k]==v for k,v in storage[2].items())
    assert evidence['hashes']=={'phase2_20261225/population/'+name+'.parquet':meta['opening_sha256']}
    routes=read(paths[0])['routes']
    assert len(routes)==len({x['file'] for x in routes})==end+2
    jobs={Path(x['directory']).name:x for x in routes if x['storage']=='sqlite+zstd'}
    assert set(jobs)=={f'p{i:02}' for i in range(1,end+1)}
    for job,x in jobs.items():
        assert host_for(int(job[1:]),x['source_sha256'])==x['host']
    return [x['file'] for x in jobs.values()]

def run(start=61):
    plan=choices(start)
    end=start+23
    tag=f'ranges_{start:03}_{end:03}'
    pinned=[dict(file=r['file'],job=f'p{i:02}',host=host_for(i,r['official_sha256']),sha256=r['official_sha256'],
               bytes=int(r['bytes'])) for i,r in enumerate(plan,start)]
    pin=R/(tag+'.json')
    if not pin.exists():js(pin,pinned)
    assert read(pin)==pinned
    print(now(),sum(r['bytes'] for r in pinned),flush=True)
    if '--run' not in sys.argv:return
    wait_file(R/f'xml{start-1}_months18_storage.json',timeout=14400)
    # Use the exact prior receipts for scheduling only. If a partially
    # published batch exists, repeat full checks before publishing again.
    if start>=733 and not (R/f'xml{end}_months18.json').exists():
        prior_files=committed_routes(start-1)
    else:
        prior_files=[verify(i)['file'] for i in range(1,start)]
    if start>=85:
        routes=read(R/f'catalog_xml{start-1}_months18.json')['routes']
        assert len(routes)==start+1 and {x['file'] for x in routes}.isdisjoint(r['file'] for r in plan)
        prior={x['file'] for x in routes}
        assert len(set(prior_files))==start-1 and set(prior_files)<=prior
    ensure_space(230 if start>=2485 else 210)
    for host in ('gpu04','gpu05'):
        remote(host,f'cd {ROOT}/control && python3 -B -c "import node_audit as a;assert a.shutil.disk_usage(a.ROOT).free>1000000000000"')
    def report(passed,failures):
        counts=Counter()
        for x in passed.values():counts.update(x['counts'])
        js(R/(tag+'_progress.json'),dict(utc=now(),planned=24,verified=len(passed),jobs=sorted(passed),
                   counts=counts,failures=failures,remaining=[r['job'] for r in pinned if r['job'] not in passed]))
    fast=637<=start<=3085 and '--after-catalog' in sys.argv
    def handle(ref):
        i=int(ref['job'][1:])
        r=plan[i-start]
        assert i in range(start,end+1) and r['file']==ref['file']
        if not fast and not (home/(ref['job']+'.proof')).exists():
            fetch.run([r])
        try:
            process_one(i-1,r)
        except subprocess.CalledProcessError as exc:
            # A detached decoder may still be writing. Reattach, never start a duplicate.
            if i<565 or exc.returncode not in (1,255):raise
            from resume_body_jobs import wait_job
            wait_job(i)
            if not (home/(ref['job']+'.proof')).exists():raise
        rec=verify(i)
        assert all(rec[k]==ref[k] for k in ('job','file','sha256','host'))
        return rec
    report({},{})
    stop=threading.Event()
    with ThreadPoolExecutor(max_workers=1) as downloader:
        ahead=downloader.submit(prefetch_next,start,stop,start>=709) if fast else None
        published=False
        try:
            workers=available_workers() if fast and start>=685 else (4 if fast else 1)
            print(now(),'dispatch',start,end,'workers_per_host',workers,flush=True)
            passed,failures=dispatch_by_host(pinned,handle,workers,report)
            assert len(passed)==24 and not failures,failures
            publish_batch(start,end)
            published=True
        finally:
            # After success the parent would fetch the remainder serially. Finish
            # this one bounded batch here, leaving the parent to recheck digests.
            if not published:stop.set()
            if ahead:
                try:ahead.result()
                except Exception as ex:
                    print(now(),'prefetch paused, parent rechecks before use',type(ex).__name__,str(ex)[:160],flush=True)
def publish_batch(start,end):
    if start>=1909:
        if start not in range(1909,3086,24) or end!=start+23:
            raise ValueError('out-of-range remote merge')
        from remote_merge import publish_batch as publish_remote
        return publish_remote(start,end)
    name=f'xml{end}_months18'
    if not (R/(name+'.json')).is_file():checkpoint(end,18)
    path=S/(name+'.parquet')
    meta=read(R/(name+'.json'))
    assert meta['routed']==end+2 and sha(path)==meta['opening_sha256']
    files={'routing/'+n:R/n for n in ('catalog_'+name+'.json',name+'.json')}
    publish=group
    if start>=133:
        from resume_rosters import transfer
        publish=transfer
    acks=[publish(h,name+'_catalog',files) for h in ('gpu04','gpu05')]
    acks.append(publish('gpu04',name+'_evidence',{'population/'+path.name:path}))
    js(R/(name+'_storage.json'),acks)
if __name__=='__main__':run(85 if '--next' in sys.argv else 61)
