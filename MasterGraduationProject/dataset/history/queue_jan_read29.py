"""Gather January revision evidence for a separate review queue. No eligibility decisions."""
from jan_download29 import lock,RAW
from jan_ranges import retrieve,read,encoded,save,digest,HOME,R,P,sha,D,now,ensure_space
from jan_extra29 import groups,cut
from jan_repair_verify import verify_block
from archive_frame29 import pack,HOSTS
from base import js
from collections import Counter,defaultdict
import gzip,json,time,sys,requests

ROOT=HOME/'queue_jan29'
TARGETS=ROOT/'targets.json.gz'
PLAN=R/'queue_jan_targets29.json'
REPORT=R/'queue_jan_read29.json'
STATE=R/'queue_jan_read29_progress.json'
STORED=R/'queue_jan_storage29.json'
DETAIL=ROOT/'checked.jsonl.gz'
INDEX=ROOT/'signed_blocks.json'
MAP=R/'queue_map29.json'
PIN='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
CATEGORIES={'stable_rosters_no_opening','stable_rosters_different_opening','stable_and_matching_needs_prior_review'}

def load():
    assert __debug__ and sha(MAP)==PIN
    queue=HOME/'queue_map29.jsonl.gz'
    assert sha(queue)==read(MAP)['data_sha256'] and sha(TARGETS)==read(PLAN)['targets_sha256']
    with gzip.open(queue,'rb') as f:prior={r['page_id']:r for r in map(json.loads,f) if r['next_check'] in CATEGORIES}
    data=json.loads(gzip.decompress(TARGETS.read_bytes()))
    ts={r['page_id']:r for r in data['targets']}
    hs={r['page_id']:r for r in data['held']}
    assert len(prior)==len(data['targets'])+len(data['held'])==1329 and prior.keys()==ts.keys()|hs.keys()
    assert not ts.keys()&hs.keys()
    for pid,t in ts.items():
        p=prior[pid]
        assert p['stable'] and p['jan_ordinary'] and p['dec_ordinary'] and p['jan_rev']==t['rev']
        assert t['nbytes']==p['jan_bytes'] and t['ts']<'2025-02-01' and t['previous']==p['next_check']
        assert t['title'].replace(' ','_')==p['jan_title'].replace(' ','_')
    ids=[pid for b in data['blocks'] for pid in b['pages']]
    assert len(ids)==len(ts) and set(ids)==ts.keys()
    return prior,data,ts,hs

def blobpath(b):
    return ROOT/'raw'/f"{b['source']:02d}_{b['start']}.block"

def cached(b):
    tag=b['cached']
    if tag=='extra29':path=HOME/'extra29/selected.bin'
    else:
        assert tag.startswith('j29_') and tag[4:].isdigit()
        path=RAW/tag/'blocks.bin'
    with path.open('rb') as f:
        f.seek(b['offset']);raw=f.read(b['size'])
    assert digest(raw)==b['sha256']
    return raw

def source_class(p,verified):
    if not verified:return 'snapshot_requires_review'
    if p['opening_rev'] is None:return 'snapshot_found_no_annual_head'
    if p['opening_rev']!=p['jan_rev']:return 'snapshot_found_annual_differs'
    if p['quality']=='missing':return 'snapshot_found_annual_missing_text'
    return 'snapshot_found_retain_prior_review'

def run(network):
    t0=time.monotonic()
    while not PLAN.is_file():
        if not network or time.monotonic()-t0>2700:raise TimeoutError('waiting for source plan')
        time.sleep(5)
    prior,data,targets,held=load()
    jobs=groups(data,262144)
    blocks={(b['xml'],b['start']):b for b in data['blocks']}
    assert len(blocks)==len(data['blocks'])
    if network:
        ensure_space(180)
        (ROOT/'raw').mkdir(exist_ok=True)
    count=0;received=0;proofs={};lengths={}
    def status(err=None,closed=False):
        if network:js(STATE,dict(utc=now(),expected=len(jobs),done=count,received=received,closed=closed,error=err,
                                 targets=len(targets),held=len(held),queue_only=True,draw_allowed=False))
    status()
    try:
        with requests.Session() as client:
            for i,job in enumerate(jobs):
                path=ROOT/'raw'/f'request_{i:04d}.json'
                if not path.exists():
                    if not network:raise FileNotFoundError(path)
                    for j in range(5):
                        try:raw,meta=retrieve(client,job['xml'],job['start'],job['end']);break
                        except (OSError,requests.RequestException):
                            if j==4:raise
                            time.sleep(4*(j+1))
                    parts=[]
                    for a,piece,ids in cut(raw,job):
                        b=blocks[job['xml'],a]
                        assert ids==b['pages'] and 'cached' not in b
                        save(blobpath(b),piece)
                        parts.append(digest(piece))
                    save(path,encoded(dict(job=digest(encoded(job)),meta=meta,parts=parts)))
                    time.sleep(.25)
                proof=read(path);m=proof['meta']
                assert proof['job']==digest(encoded(job)) and m['start']==job['start']
                assert m['end']==(job['end'] if job['end'] is not None else m['length']-1)
                assert lengths.setdefault(job['xml'],m['length'])==m['length']
                for (a,end,ids),h in zip(job['blocks'],proof['parts'],strict=True):
                    assert sha(blobpath(blocks[job['xml'],a]))==h
                    proofs[(job['xml'],a)]=h
                count+=1;received+=m['bytes']
                if count%10==0 or count==len(jobs):status();print(now(),count,len(jobs),received,flush=True)
        seen={};index=[];stores={host:bytearray() for host in HOSTS}
        for b in data['blocks']:
            raw=cached(b) if 'cached' in b else blobpath(b).read_bytes()
            if 'cached' not in b:assert proofs[b['xml'],b['start']]==digest(raw)
            assert b['end'] is None or len(raw)==b['end']-b['start']+1
            host=min(stores,key=lambda h:len(stores[h]))
            index.append(dict(host=host,offset=len(stores[host]),size=len(raw),sha256=digest(raw),
                         xml=b['xml'],start=b['start'],pages=b['pages']))
            stores[host].extend(raw)
            subset={p:targets[p] for p in b['pages']}
            assert all((v['xml'],v['start'],v['end_inclusive'])==(b['xml'],b['start'],b['end']) for v in subset.values())
            for row in verify_block(raw,subset):
                pid=row['page_id'];assert pid not in seen
                seen[pid]=dict(**row,host=host,previous=prior[pid]['next_check'],
                       review=source_class(prior[pid],row['verified']))
        assert seen.keys()==targets.keys()
        payload=gzip.compress(b''.join(encoded(seen[p]) for p in sorted(seen)),mtime=0)
        if network:
            for host,buf in stores.items():save(ROOT/(host+'.bin'),bytes(buf))
            save(DETAIL,payload);save(INDEX,encoded(index))
        assert DETAIL.read_bytes()==payload and read(INDEX)==index
        assert all(sha(ROOT/(h+'.bin'))==digest(v) for h,v in stores.items())
        counts=Counter(r['review'] for r in seen.values())
        result=dict(plan=sha(PLAN),script=sha(D/'queue_jan_read29.py'),queue_sha256=PIN,targets=len(targets),
            held=len(held),requests=count,bytes=received,blocks=len(index),cached=sum('cached' in b for b in data['blocks']),
            classifications=counts,reasons=Counter(r['reason'] for r in seen.values()),details_sha256=sha(DETAIL),
            index_sha256=sha(INDEX),by_host={h:len(v) for h,v in stores.items()},outside_current_candidates=True,
            draw_allowed=False,integrated=False,full_archive_verified=False,
            limits='Rechecking a dated snapshot on original IDs. Neither eligibility nor restoration of an unavailable history is implied.')
        if network:save(REPORT,encoded(result))
        assert REPORT.read_bytes()==encoded(result)
        print(now(),dict(counts),flush=True)
        common=[MAP,REPORT,DETAIL,INDEX,TARGETS,PLAN,D/'queue_jan_read29.py',D/'queue_jan_targets29.py',
                D/'queue_jan_targets29_index.py',ROOT/'index.json.gz',D/'queue_map29.py',HOME/'queue_map29.jsonl.gz',
                D/'jan_repair_verify.py',D/'jan_extra29.py',D/'jan_ranges.py',D/'archive_frame29.py']
        acks={}
        for h in HOSTS:
            files={p.name:p for p in common}
            files[h+'.bin']=ROOT/(h+'.bin')
            acks[h]=pack(h,'queue_jan_review29',files,network and not STORED.exists())
        storage=dict(hosts=acks,outside_current_candidates=True,draw_allowed=False,integrated=False)
        if network:save(STORED,encoded(storage))
        assert read(STORED)==storage
        status(closed=True);print(now(),sha(STORED))
    except Exception as e:
        status(type(e).__name__+': '+str(e)[:170]);raise

if __name__=='__main__':
    with lock('queue_jan'):run(sys.argv[1:]==['--follow'])
