"""Low-priority read ahead for signed volumes. The main verifier alone records completed work."""
from base import D,R,sha,now,js
import history_resolve29 as h
from history_ship29 import guard,read,DIR,PLAN,PIN,STATUS as TRANSFER
from concurrent.futures import ThreadPoolExecutor
import concurrent.futures,os,time,sys
DEST=h.FOUND
SCRATCH=DIR/'ahead29'
MARKER=R/'history_ahead29_progress.json'
PINS={'history_resolve29.py':'b559e9e625a4ac0ec6cbc66a21a004d8dedcf694e7f8f32c7ae8e75aca61b937',
'history_member29.py':'a83e44817e148012a97115372c0a38cbacab0bb84d59518b68b8df43d3c42996',
'history_ship29.py':'e5a7e90346a37aec6c15122b40308ad257afca911ffa7629a70f488540d5f0a6',
'redirect_source.py':'a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'}
def name(n):return '%03d.json.gz'%n
def opportunities(jobs,host,signed,progress,occupied,existing):
    # Leave the active item and another still-unprocessed volume entirely with the primary worker.
    if host not in progress['active'] or progress['errors']:return []
    active=progress['active'][host]
    lane=[j['seq'] for j in jobs if j['host']==host and str(j['seq']) in signed and
          j['seq']>active and str(j['seq']) not in progress['proofs'] and j['seq'] not in existing]
    return [n for n in lane[1:] if n not in occupied]
def ready(alljobs,host,occupied):
    filled={x['seq'] for x in alljobs if (DEST/name(x['seq'])).exists()}
    return opportunities(alljobs,host,read(TRANSFER)['signed_proofs'],read(h.PROGRESS),occupied,filled)
def run():
    assert __debug__ and os.name=='nt' and sha(PLAN)==PIN
    for k,v in PINS.items():assert sha(D/k)==v
    jobs=read(PLAN)['jobs'];targets=h.refs();code=h.CODE.read_text('utf8')
    # These bindings are private to this Python process. No writes to the primary validation directory.
    h.FOUND=SCRATCH/'observations';h.CHECKS=SCRATCH/'validation'
    for p in [h.FOUND,h.CHECKS]:p.mkdir(exist_ok=True,parents=True)
    assert h.FOUND!=DEST and DEST.is_dir()
    running={};complete={};failures={};start=time.monotonic()
    def progress(closed=False):
        js(MARKER,dict(utc=now(),active=sorted(running.values()),attempts=complete,errors=failures,
            closed=closed,integrated=False,draw_allowed=False,authoritative=False))
    def consume(f,n):
        try:
            doc,signature=f.result()
            job=jobs[n-1];src=h.FOUND/name(n);dst=DEST/name(n)
            assert sha(src)==doc['observation']
            if n in ready(jobs,job['host'],set()):
                # Atomic, exclusive insertion. A worker that has reached this ID takes precedence.
                try:os.link(src,dst);outcome='offered'
                except FileExistsError:outcome='already_produced'
                assert sha(dst)==doc['observation']
            else:outcome='kept_separate'
            complete[str(n)]=dict(host=job['host'],state=outcome,proof=signature,observation=doc['observation'])
            print(now(),n,outcome,flush=True)
        except Exception as exc:
            failures[str(n)]=type(exc).__name__+' '+str(exc)[:120]
            print(now(),n,failures[str(n)],flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        progress()
        while True:
            for f in [f for f in running if f.done()]:
                consume(f,running.pop(f));progress()
            current=read(h.PROGRESS)
            if current['errors'] or current['closed'] or time.monotonic()-start>86400 or failures:break
            for host in ['gpu04','gpu05']:
                slots=2-sum(jobs[n-1]['host']==host for n in running.values())
                exclude=set(running.values())|set(map(int,complete))
                for n in ready(jobs,host,exclude)[:slots]:
                    job=jobs[n-1];assert job['seq']==n and job['host']==host
                    running[pool.submit(h.inspect,job,targets,True,code)]=n
                    progress();print(now(),host,n,'start',flush=True)
            if not running and read(TRANSFER)['closed']:break
            time.sleep(8)
        for f in concurrent.futures.as_completed(list(running)):consume(f,running.pop(f))
    progress(True)
if __name__=='__main__':
    if sys.argv[1:]!=['--follow']:raise ValueError('use --follow')
    with guard('ahead'):run()
