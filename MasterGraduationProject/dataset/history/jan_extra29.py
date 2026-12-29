"""Fetch January exact-revision blocks missing from previous signed batches, then audit."""
import collections,sys,time,gzip,msvcrt,io
from collections import Counter
from jan_extra29_plan import DIR,PLAN,SPEC,PINS
from base import D,R,sha,js,now,ensure_space
import requests
from jan_ranges import retrieve,read,encoded,save,digest
from jan_repair_verify import verify_block
from jan_download29 import RAW
from candidate_merge29 import bound,assess
from jan_plan29 import spans

STATE=R/'jan_extra29_progress.json'
FINAL=R/'jan_extra29.json'
BLOCKS=DIR/'blocks'
DETAILS=DIR/'checks.jsonl.gz'
SOURCE=DIR/'selected.bin'
INDEX=DIR/'index.json'
RUN=DIR/'ranges.json'

def get_plan():
    doc=read(PLAN)
    assert __debug__ and doc['pins']==PINS and sha(SPEC)==doc['locator_sha256']
    assert doc['script']==sha(D/'jan_extra29_plan.py')
    for key,h in PINS.items():assert sha(R/(key+'.json'))==h
    data=read(SPEC)
    assert len(data['targets'])==640 and len(data['held'])==21
    assert all(r['rev']!=r['jan_rev'] for r in data['held'])
    return data

def groups(item,penalty):
    assert type(penalty) is int and 0<=penalty<=2**20
    by_xml=collections.defaultdict(list)
    for b in item['blocks']:
        if 'cached' not in b:by_xml[b['xml']].append([b['start'],b['end'],b['pages']])
    return [dict(xml=xml,**s) for xml,part in by_xml.items() for s in spans(part,penalty=penalty,cap=16*2**20)]

def estimate():
    item=get_plan()
    for penalty in (0,65536,131072,262144,524288,1048576):
        jobs=groups(item,penalty)
        print(penalty,len(jobs),sum(j['end']-j['start']+1 for j in jobs if j['end'] is not None))

def path_for(b):
    return BLOCKS/('%02d_%010d.block'%(b['source'],b['start']))

def cut(data,job):
    slices=[]
    for a,b,ids in job['blocks']:
        first=a-job['start'];last=b-job['start']+1 if b is not None else len(data)
        assert 0<=first<last<=len(data)
        piece=data[first:last]
        assert piece.startswith(b'BZh')
        slices.append((a,piece,ids))
    return slices

def fetch(penalty):
    item=get_plan()
    ensure_space(220)
    BLOCKS.mkdir(exist_ok=True)
    blocks={(b['xml'],b['start']):b for b in item['blocks']}
    jobs=groups(item,penalty)
    save(RUN,encoded(dict(plan=sha(PLAN),penalty=penalty,jobs=jobs)))
    done=received=0
    def progress(issue=None):
        js(STATE,dict(utc=now(),plan=sha(PLAN),ranges=sha(RUN),planned=len(jobs),downloaded=done,
            received=received,error=issue,draw_allowed=False,integrated=False,closed=(done==len(jobs))))
    progress()
    try:
        with requests.Session() as session:
            for n,job in enumerate(jobs):
                proof=BLOCKS/('%04d.json'%n)
                if not proof.exists():
                    raw,meta=retrieve(session,job['xml'],job['start'],job['end'])
                    records=[]
                    for a,piece,ids in cut(raw,job):
                        b=blocks[job['xml'],a]
                        assert ids==b['pages'] and 'cached' not in b
                        save(path_for(b),piece)
                        records.append(dict(start=a,bytes=len(piece),digest=digest(piece)))
                    save(proof,encoded(dict(request=digest(encoded(job)),transfer=meta,blocks=records)))
                    time.sleep(.18)
                record=read(proof)
                assert record['request']==digest(encoded(job))
                for segment in record['blocks']:
                    assert sha(path_for(blocks[job['xml'],segment['start']]))==segment['digest']
                done+=1
                received+=record['transfer']['bytes']
                if done%5==0 or done==len(jobs):
                    progress()
                    print(now(),done,len(jobs),received,flush=True)
    except Exception as exc:
        progress(type(exc).__name__+' '+str(exc)[:200])
        raise
    audit(False)

def read_block(b,previous):
    if 'cached' in b:
        path=RAW/b['cached']/'blocks.bin'
        with path.open('rb') as f:
            f.seek(b['offset']);raw=f.read(b['size'])
        assert digest(raw)==b['sha256']
    else:
        raw=path_for(b).read_bytes()
        assert digest(raw)==previous[b['xml'],b['start']]
    if b['end'] is not None:assert b['end']==b['start']+len(raw)-1
    return raw

def verdict(t,row,prior):
    assert t['page_id']==row['page_id']==prior['page_id'] and t['rev']==row['rev']==prior['rev']
    if not row['verified']:return 'snapshot_'+row['reason']
    assert row['reason']=='ok'
    if t['previous']=='different_revision':return 'hold_revision_conflict'
    if t['title']!=prior['title']:return 'hold_title'
    return assess(prior,dict(row,ties=1))

def audit(check):
    item=get_plan()
    run=read(RUN)
    assert run['plan']==sha(PLAN) and run['jobs']==groups(item,run['penalty'])
    evidence=Counter(); previous={};sizes={};remote_bytes=0;proofs={}
    for n,job in enumerate(run['jobs']):
        path=BLOCKS/('%04d.json'%n)
        proof=read(path);meta=proof['transfer']
        proofs[path.name]=proof
        assert proof['request']==digest(encoded(job))
        assert sizes.setdefault(job['xml'],meta['length'])==meta['length']
        assert meta['start']==job['start'] and meta['end']==(meta['length']-1 if job['end'] is None else job['end'])
        assert meta['bytes']==meta['end']-meta['start']+1
        remote_bytes+=meta['bytes']
        for part,(start,end,ids) in zip(proof['blocks'],job['blocks'],strict=True):
            assert part['start']==start and part['bytes']==(end if end is not None else meta['end'])-start+1
            assert (job['xml'],start) not in previous
            previous[job['xml'],start]=part['digest']
    targets={r['page_id']:r for r in item['targets']}
    data=bound()
    refs={r[0]:dict(zip(data['columns'],r,strict=True)) for r in data['rows'] if r[0] in targets}
    del data
    seen={};index=[];by_prior=collections.defaultdict(Counter);rawfile=io.BytesIO()
    for b in item['blocks']:
        raw=read_block(b,previous)
        offset=rawfile.tell()
        rawfile.write(raw)
        index.append(dict(**b,local_offset=offset,retained_bytes=len(raw),block_sha256=digest(raw)))
        subset={p:targets[p] for p in b['pages']}
        for t in subset.values():
            assert (t['xml'],t['start'],t['end_inclusive'])==(b['xml'],b['start'],b['end'])
        for row in verify_block(raw,subset):
            p=row['page_id'];t=targets[p]
            assert p not in seen
            k=verdict(t,row,refs[p])
            evidence[row['reason']]+=1
            by_prior[t['previous']][k]+=1
            seen[p]=dict(**row,prior=t['previous'],assessment=k,source=t['source'],start=t['start'],
                         origin=b.get('cached','new'),title_equal=t['title']==refs[p]['title'])
    assert seen.keys()==targets.keys()
    def publish(path,raw):
        if check:assert path.read_bytes()==raw
        else:save(path,raw)
    publish(SOURCE,rawfile.getvalue())
    publish(INDEX,encoded(dict(sha256=sha(SOURCE),blocks=index,requests=proofs)))
    details=b''.join(encoded(seen[p]) for p in sorted(seen))
    publish(DETAILS,gzip.compress(details,compresslevel=4,mtime=0))
    assert gzip.decompress(DETAILS.read_bytes())==details
    final=dict(sha256={p.relative_to(D).as_posix():sha(p) for p in [PLAN,SPEC,RUN,INDEX,SOURCE,DETAILS,D/'jan_extra29.py',
         D/'jan_repair_verify.py',D/'jan_ranges.py',D/'candidate_merge29.py']},targets=len(seen),request_count=len(proofs),
         received=remote_bytes,stored=SOURCE.stat().st_size,evidence=evidence,by_prior=by_prior,
         checked=Counter(r['assessment'] for r in seen.values()),other_versions_held=len(item['held']),
         integrated=False,draw_allowed=False,full_archive_sha1_verified=False,full_history=False,
         limits='Opening revision evidence only. Retain later missing or changed ownership separately. No sample decisions.')
    publish(FINAL,encoded(final))
    print(final['evidence'],final['checked'],sha(FINAL))

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    if sys.argv[1:]==['--estimate']:estimate()
    elif sys.argv[1:]==['--check']:audit(True)
    elif len(sys.argv)==3 and sys.argv[1]=='--fetch':
        with (DIR/'extra.lock').open('a+b') as guard:
            guard.seek(0);msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            fetch(int(sys.argv[2]))
    else:raise ValueError('--estimate, --check, --fetch penalty_in_bytes')
