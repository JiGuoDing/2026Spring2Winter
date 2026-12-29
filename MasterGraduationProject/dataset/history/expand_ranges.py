"""Third bounded acquisition pass. Queue only after the preceding 36 receipts are published."""
from next_archives import *
from body_checkpoint import verify
def selected():
    old=json.loads((R/'catalog_xml30_months15.json').read_bytes())
    blocked={x['file'] for x in old['routes']}
    blocked.update(x['file'] for x in json.loads((R/'next_archives.json').read_bytes()))
    assert len(blocked)==38
    span=[x for x in rows(R/'annual_archive_routes.csv') if x['kind']=='range' and x['file'] not in blocked
          and not any(int(x['start_page'])<=j<=int(x['end_page']) for j in old['revision_pieces_pending'])]
    # Systematic spacing over unprocessed ranges. No conditions on title, edits, visits or reuse value.
    officials={r['file']:r for r in inventory() if r.get('kind')=='text'}
    seq=[officials[span[(4*j+1)*len(span)//96]['file']] for j in range(24)]
    assert len({r['file'] for r in seq})==24
    return seq
def main():
    seq=selected()
    info=[dict(host='gpu04' if i%2==0 else 'gpu05',job=f'p{i+1:02}',file=r['file'],sha256=r['official_sha256'],
               bytes=int(r['bytes'])) for i,r in enumerate(seq,36)]
    f=R/'more_ranges.json'
    if not f.exists():js(f,info)
    assert json.loads(f.read_bytes())==info
    print('scheduled archive bytes',sum(r['bytes'] for r in info),flush=True)
    if '--run' not in sys.argv:return
    failures={};jobs={}
    def record(state):
        done=[];counts=Counter()
        for i in range(37,61):
            if (home/f'p{i:02}.proof').exists():
                item=verify(i)
                assert item['file']==seq[i-37]['file']
                done.append(item['job']);counts.update(item['counts'])
        js(R/'more_ranges_progress.json',dict(utc=now(),state=state,planned=24,verified=len(done),
            jobs=done,counts=counts,failures=failures))
    def wait_host(host):
        if host in jobs:
            job,task=jobs.pop(host)
            try:task.result()
            except Exception as e:failures[job]=type(e).__name__+' '+str(e)[:220]
            record('processing')
    record('waiting_for_checked_catalog_36')
    for _ in range(180):
        if (R/'xml36_months15_storage.json').exists():break
        time.sleep(60)
    else:raise TimeoutError('prerequisite not verified')
    for i in range(1,37):verify(i)
    ensure_space(210)
    for node in ('gpu04','gpu05'):
        remote(node,f'cd {ROOT}/control && python3 -B -c "import node_audit as a;assert a.shutil.disk_usage(a.ROOT).free>1000000000000"')
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i,r in enumerate(seq,36):
            m=info[i-36];h=m['host']
            wait_host(h)
            if len(failures)>=2:break
            if (home/(m['job']+'.proof')).exists():continue
            try:
                fetch.run([r])
                jobs[h]=(m['job'],pool.submit(process_one,i,r))
            except Exception as e:failures[m['job']]=type(e).__name__+' '+str(e)[:220]
            record('processing')
        for host in list(jobs):wait_host(host)
    record('review_required' if failures else 'verified')
    if failures:raise RuntimeError(failures)
if __name__=='__main__':main()
