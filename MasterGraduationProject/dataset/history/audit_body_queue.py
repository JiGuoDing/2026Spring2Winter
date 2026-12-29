"""Read-only inventory of staged sources and verified CPU shards, separated from admitted bodies."""
from body_checkpoint import verify,Counter,home,load_json,R,now,js,source,sha
from pathlib import Path
import time,sys,json,hashlib
from run_evidence import MONITORED_ENDS,QUEUE_WAIT_SECONDS

def previous_report(prior=900):
    # The original queue owner validates local raw archives and receipts.
    # Read a single atomic report so that all inherited totals share a timestamp.
    assert prior in (900,*MONITORED_ENDS)
    raw=(R/f'body_queue{prior}.json').read_bytes()
    prev=json.loads(raw)
    assert prev['checks']=='input and probe receipts, no eligibility claims'
    assert not prev['sample_drawn'] and not prev['additional']
    assert prev['integrated_through']<=prev['verified']<=prior
    assert prev['verified']==sum(x['verified'] for x in prev['batches'].values())
    assert prev['verified']==prev['integrated_through']+len(set(prev['awaiting_review']))
    expected={'ranges_001_228':228,**{f'ranges_{i}_{i+23}':24 for i in range(229,prior,24)}}
    assert {k:b['planned'] for k,b in prev['batches'].items()}==expected
    assert all(0<=b['verified']<=b['planned'] for b in prev['batches'].values())
    if prior in (1332,2484) or (prior==1908 and prev['integrated_through']==prior):
        assert prev['verified']==prev['integrated_through']==prior
        assert all(b['stored'] and not b['open_errors'] for b in prev['batches'].values())
    if prior==2484:
        assert prev['counts']==load_json(R/'xml2484_months18.json')['counts']
        assert prev['bodies']==load_json(R/'review_status2484.json')['bodies']
        assert not prev['awaiting_counts']
    return prev,hashlib.sha256(raw).hexdigest()

def new_reservations(prior=1044):
    """Check only metadata for already verified archives."""
    baseline={1044:876,1908:1428}.get(prior,prior)
    end=MONITORED_ENDS[prior]
    ref=load_json(R/f'route_coverage{baseline}.json')
    assert (ref['baseline'],ref['reserved_through'],ref['first'],ref['last'])==(baseline,prior,prior+1,end)
    assert len(ref['selected'])==end-prior
    assert ref['inventory_sha256']==sha(R/'annual_archive_routes.csv')
    if prior in (1908,2484):
        state=load_json(R/f'review_status{baseline}.json')
        assert (ref['frame'],ref['queue'])==(state['combined_sha256'],state['todo_sha256'])
        assert ref['checkpoint_sha256']==sha(R/f'history_checkpoint{baseline}.json')
        assert ref['tail_sha256']==sha(R/f'independent_after{end}.json')
        if prior==2484:
            assert ref['previous_tail_sha256']==sha(R/'independent_after2484.json')
            earlier=load_json(R/'independent_after2484.json')['independent']
            tail=load_json(R/'independent_after3108.json')['independent']
            identity=lambda r:(r['file'],r['size'],r['sha256'])
            assert len(earlier)==649 and len(tail)==25
            assert Counter(map(identity,earlier))==Counter(map(identity,ref['selected']+tail))
        assert not (ref['uses_activity'] or ref['membership_changed'] or ref['draw_allowed'])
    names={r['file'] for r in load_json(R/f'catalog_xml{baseline}_months18.json')['routes']}
    assert len(names)==baseline+2
    hashes=[]
    for n in range(baseline+1,prior+1,24):
        path=R/f'ranges_{n}_{n+23}.json'
        hashes.append(sha(path))
        names.update(r['file'] for r in load_json(path))
    assert hashes==ref['reservation_sha256'] and len(names)==prior+2
    return names,ref['selected']

def check_batch(pinned,lo,selected,seen,prior=1044):
    assert len(pinned)==24 and {item['host'] for item in pinned}=={'gpu04','gpu05'}
    if prior==2484:
        assert Counter(item['host'] for item in pinned)=={'gpu04':8,'gpu05':16}
    assert lo in range(prior+1,MONITORED_ENDS[prior],24)
    for i,item in enumerate(pinned,lo):
        r=selected[i-prior-1]
        assert (item['job'],item['file'],item['bytes'],item['sha256'])==(f'p{i}',r['file'],r['size'],r['sha256'])
        assert r['file'] not in seen
        seen.add(r['file'])

def snapshot(cache):
    rec=load_json(R/'guarded_status.json')
    integrated=set(range(1,rec['continuous']+1))|set(rec['additional'])
    batches={}
    counts=Counter()
    delta=Counter()
    pending=[]
    files=set()
    end=468 if (R/'ranges_445_468.json').is_file() else 324 if (R/'ranges_301_324.json').is_file() else 300
    pair=next((n for n in MONITORED_ENDS if f'--after{n}' in sys.argv or f'--inherit{n}' in sys.argv),None)
    if pair:
        flags={x for x in sys.argv if x.startswith(('--after','--inherit'))}
        if flags!={f'--after{pair}',f'--inherit{pair}'}:
            raise ValueError(f'Use --after{pair} --inherit{pair} together')
        end=MONITORED_ENDS[pair]
        assert (R/f'ranges_{end-23}_{end}.json').is_file()
    elif '--after900' in sys.argv:
        assert (R/'ranges_1021_1044.json').is_file()
        end=1044
    elif '--after756' in sys.argv:
        assert (R/'ranges_877_900.json').is_file()
        end=900
    elif '--after612' in sys.argv:
        assert (R/'ranges_733_756.json').is_file()
        end=756
    elif '--after468' in sys.argv:
        assert (R/'ranges_589_612.json').is_file()
        end=612
    starts=[1,*range(229,end,24)]
    inherited=None
    if '--inherit900' in sys.argv or pair:
        prior=pair or 900
        assert end==MONITORED_ENDS.get(prior,1044)
        prev,h=previous_report(prior)
        inherited=dict(path=f'body_queue{prior}.json',utc=prev['utc'],sha256=h,verified=prev['verified'])
        starts=range(prior+1,end+1,24)
        batches.update(prev['batches'])
        counts.update(prev['counts'])
        if rec['continuous']<prior or prev['verified']<prior:
            rec=dict(continuous=prev['integrated_through'],additional=[],bodies=prev['bodies'])
            pending.extend(prev['awaiting_review'])
            delta.update(prev['awaiting_counts'])
        integrated=set(range(1,rec['continuous']+1))|set(rec['additional'])
        if pair:
            if 'selected' not in cache:cache['reserved'],cache['selected']=new_reservations(prior)
            planned=set(cache['reserved'])
            if prior in (1908,2484):
                baseline=1428 if prior==1908 else 2484
                placement=load_json(R/f'placement_{prior+1}_{end}.json')
                assert placement['routes_sha256']==sha(R/f'route_coverage{baseline}.json')
                assert placement['scan_sha256']==sha(R/f'storage_before{end}.json')
                assert len(placement['jobs'])==end-prior
        elif 'reserved' not in cache:
            names={r['file'] for r in load_json(R/'catalog_xml660_months18.json')['routes']}
            for n in range(661,901,24):
                names.update(r['file'] for r in load_json(R/f'ranges_{n}_{n+23}.json'))
            assert len(names)==902
            cache['reserved']=names
    for lo in starts:
        hi=228 if lo==1 else lo+23
        tag=f'ranges_{lo:03}_{hi:03}'
        pinned=load_json(R/(tag+'.json')) if lo>1 else None
        if lo>=1045:check_batch(pinned,lo,cache['selected'],planned,prior)
        if lo>=1909:
            assert all(r==dict(job=r['job'],**placement['jobs'][r['job']]) for r in pinned)
        progress=R/(tag+'_progress.json')
        failed=set(load_json(progress)['failures']) if progress.exists() else set()
        ok=[]
        sources=0
        for i in range(lo,hi+1):
            job=f'p{i:02}'
            plan=pinned[i-lo] if pinned else None
            if plan:
                if inherited:assert plan['file'] not in cache['reserved']
                path=source(plan['file'])
                if path.exists():
                    key=(path,path.stat().st_mtime_ns,path.stat().st_size)
                    if key not in cache:
                        assert key[-1]==plan['bytes'] and sha(path)==plan['sha256']
                        cache[key]=True
                    sources+=1
            if not (home/(job+'.proof')).exists():continue
            if i not in cache:cache[i]=verify(i)
            v=cache[i]
            if plan:assert all(v[k]==value for k,value in plan.items())
            assert v['file'] not in files
            files.add(v['file'])
            ok.append(job)
            counts.update(v['counts'])
            if i not in integrated:
                pending.append(job)
                delta.update(v['counts'])
        batches[tag]=dict(verified=len(ok),planned=hi-lo+1,verified_staging=sources if pinned else None,
            recovered=sorted(failed.intersection(ok)),open_errors=sorted(failed.difference(ok)),
            stored=(R/f'xml{hi}_months18_storage.json').exists())
    total=len(files)+(inherited['verified'] if inherited else 0)
    assert total==len(integrated)+len(pending)
    hist=load_json(R/'latest_progress.json')
    item=dict(utc=now(),checks='input and probe receipts, no eligibility claims',verified=total,
        counts=counts,integrated_through=rec['continuous'],additional=rec['additional'],bodies=rec['bodies'],
        awaiting_review=pending,awaiting_counts=delta,batches=batches,
        through=hist['through'],months=hist['months'],expected=hist['expected'],sample_drawn=False)
    if inherited:item['inherited']=inherited
    js(R/(f'body_queue{end}.json' if end>300 else 'body_queue.json'),item)
    print(item['utc'],total,len(pending),[b['open_errors'] for b in batches.values() if b['open_errors']],flush=True)
    return total==rec['continuous']==end
if __name__=='__main__':
    if not __debug__:raise RuntimeError('body queue audit requires assertions')
    cache={}
    for _ in range(QUEUE_WAIT_SECONDS//90 if any(f'--after{n}' in sys.argv for n in (1908,2484)) else 1000):
        if snapshot(cache) or '--follow' not in sys.argv:break
        time.sleep(90)
    else:raise TimeoutError('queue monitor stopped before final integration')
