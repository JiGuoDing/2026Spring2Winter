"""Probe event columns for the 640 overlap pages. Keep revision ownership separate from body checks."""
import sys,time,gzip,json,msvcrt,hashlib
from collections import Counter,defaultdict
from base import P,D,R,sha,db,now
from jan_extra29 import DIR,SPEC,PLAN,get_plan,DETAILS,FINAL
from jan_ownership29 import CHECK as OBS,FINAL as MONTHLY,identify
from jan_event_link29 import decide
from jan_ranges import read,encoded,save
from land import send
from tail_frame_store29 import execute

EVIDENCE=DIR/'events.jsonl.gz'
PRE=R/'jan_extra29_event_lookup.json'
COMBINED=DIR/'crosscheck.jsonl.gz'
OUT=R/'jan_extra29_events.json'
ARCHIVE=R/'jan_extra29_events_storage.json'
PIN='66f001fdccd6325c16150057791d0fbfa97121f79a383e44efae897852d16fae'
LABEL='jan_extra_events29'

def lookup(check=False):
    assert sha(MONTHLY)==PIN and sha(PLAN)=='9dbb7f088ba863584f4887596ae4e122c1276c4fce4a57f49c9872b541529c79'
    jobs=defaultdict(list)
    for target in get_plan()['targets']:jobs[target['ts'][:7]].append(target)
    assert len(jobs)==66
    signed=read(MONTHLY)
    assert sha(D/'jan_ownership29.py')==signed['script']
    ids={};sources={};summary=Counter()
    with db(threads=1,limit='460MB') as c:
        for month,targets in sorted(jobs.items(),reverse=True):
            proof=OBS/(month+'.json')
            proof_hash=sha(proof)
            assert signed['proofs'][month]==proof_hash
            receipt=read(proof)['bind']
            assert receipt['month']==month and receipt['script']==signed['script']
            folder=P/('events' if month>='2024-12' else 'earlier')
            meta=folder/(month+'.json')
            path=folder/(month+'.parquet')
            assert sha(meta)==receipt['metadata']
            header=read(meta)
            assert header['input']=='2026-11.enwiki.'+month+'.tsv.bz2'
            stat=path.stat()
            assert stat.st_size==header['bytes'] and stat.st_mtime_ns<=proof.stat().st_mtime_ns
            if 'parquet_sha256' in header:assert header['parquet_sha256']==receipt['sha256']
            sources[month]=dict(proof=proof_hash,file_sha256_as_previously_verified=receipt['sha256'],size=header['bytes'])
            wanted={t['rev'] for t in targets}
            assert len(wanted)==len(targets)
            observed=defaultdict(list)
            # Probe only selected columns. Narrow equality filters retain Parquet pruning.
            revs=sorted(wanted)
            for start in range(0,len(revs),4):
                chunk=revs[start:start+4]
                q=c.execute("""select page_id,rev,ts,parent,nbytes,content_hash,title,ns,source_month,source_row
                        from read_parquet(?) where entity='revision' and action='create' and
                        (""" + ' or '.join('rev=?' for _ in chunk) + """) order by rev,source_row""",[str(path),*chunk])
                names=[r[0] for r in q.description]
                for r in q.fetchall():
                    obj=dict(zip(names,r,strict=True))
                    assert obj['source_month']==month and obj['rev'] in chunk
                    obj['ts']=str(obj['ts'])
                    observed[obj['rev']].append(obj)
            assert path.stat().st_mtime_ns==stat.st_mtime_ns and path.stat().st_size==stat.st_size
            for t in targets:
                pid=t['page_id']
                assert pid not in ids
                events=observed[t['rev']]
                status=identify(t,events)
                ids[pid]=dict(page_id=pid,rev=t['rev'],prior=t['previous'],finding=status,events=events)
                summary[status]+=1
            print(now(),month,len(ids),dict(summary),flush=True)
    assert len(ids)==640
    raw=b''.join(encoded(ids[p]) for p in sorted(ids))
    if not check:save(EVIDENCE,gzip.compress(raw,compresslevel=4,mtime=0))
    assert gzip.decompress(EVIDENCE.read_bytes())==raw
    doc=encoded(dict(counts=summary,targets=640,prior_receipt=PIN,plan=sha(PLAN),script=sha(D/'jan_extra29_events.py'),
         sources=sources,details_sha256=sha(EVIDENCE),draw_allowed=False,integrated=False,
         scope='Event metadata only. Previous full-file hashes reused after receipt, metadata, length and mtime checks. No second full-file hashing.'))
    if check:assert PRE.read_bytes()==doc
    else:save(PRE,doc)

def crosscheck(check=False):
    assert sha(EVIDENCE)==read(PRE)['details_sha256'] and sha(D/'jan_extra29_events.py')==read(PRE)['script']
    assert sha(DETAILS)==read(FINAL)['sha256'][DETAILS.relative_to(D).as_posix()]
    assert sha(D/'jan_event_link29.py')==read(R/'jan_event_link29.json')['script']
    groups=defaultdict(Counter);stats=Counter();seen=set();out=[]
    with gzip.open(DETAILS,'rb') as a,gzip.open(EVIDENCE,'rb') as b:
        for r,e in zip(map(json.loads,a),map(json.loads,b),strict=True):
            assert r['page_id'] not in seen and r['prior']==e['prior']
            seen.add(r['page_id'])
            verdict=decide(r,e)
            stats[verdict]+=1
            groups[r['assessment']][verdict]+=1
            out.append(encoded(dict(page_id=r['page_id'],rev=r['rev'],prior=r['prior'],body=r['assessment'],event=verdict,
                    body_and_event_match=r['assessment']=='text_checked' and verdict=='same_revision_owner_metadata_and_digest')))
    assert len(seen)==640
    raw=b''.join(out)
    if not check:save(COMBINED,gzip.compress(raw,compresslevel=4,mtime=0))
    assert gzip.decompress(COMBINED.read_bytes())==raw
    data=encoded(dict(by_body=groups,counts=stats,compared=len(seen),body_sha256=sha(FINAL),lookup_sha256=sha(PRE),
                  details_sha256=sha(COMBINED),integrated=False,draw_allowed=False,
                  limits='Event observations are retrospective. Historical absence, withheld text, version conflicts or later ownership require independent review.'))
    if check:assert OUT.read_bytes()==data
    else:save(OUT,data)
    print(now(),dict(stats),sha(OUT),flush=True)

def store(publish=False):
    files={LABEL+'/'+p.name:p for p in [OUT,PRE,EVIDENCE,COMBINED,D/'jan_extra29_events.py']}
    hashes={'phase2_20261225/'+k:sha(v) for k,v in files.items()}
    total=sum(f.stat().st_size for f in files.values())
    expected=hashlib.sha256(''.join(v+'  '+k+'\n' for k,v in sorted(hashes.items())).encode()).hexdigest()
    hosts={}
    for host in ('gpu04','gpu05'):
        path=P/'logs'/(host+'_'+LABEL+'.json')
        if not path.exists():
            assert publish and not ARCHIVE.exists()
            assert execute(host,"""p=root/args
assert p.resolve()==p and not p.exists() and not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
print(shutil.disk_usage(root).free)""",LABEL)>10**12+total
            send(host,LABEL,files)
        ack=read(path)
        assert ack['hashes']==hashes and ack['host']==host and ack['bytes']==total
        assert execute(host,"""assert digest(root.parent/args['manifest'])==args['manifest_hash']
assert {p.relative_to(root.parent).as_posix():digest(p) for p in (root/args['dir']).iterdir()}==args['hashes']
print('true')""",dict(dir=LABEL,manifest=ack['manifest'],manifest_hash=expected,hashes=hashes))
        hosts[host]=ack
    evidence=encoded(dict(receipts=hosts,manifest_sha256=expected,integrated=False,draw_allowed=False))
    if publish:save(ARCHIVE,evidence)
    else:assert ARCHIVE.read_bytes()==evidence

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    if sys.argv[1:]==['--follow']:
        with (DIR/'events.lock').open('a+b') as lock:
            lock.seek(0);msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            if not PRE.exists():lookup()
            start=time.monotonic()
            while not FINAL.exists():
                if time.monotonic()-start>21600:raise TimeoutError('body verification pending')
                time.sleep(15)
            crosscheck()
            store(True)
    elif sys.argv[1:]==['--check']:
        lookup(True);crosscheck(True);store(False)
    else:raise ValueError('--follow or --check')
