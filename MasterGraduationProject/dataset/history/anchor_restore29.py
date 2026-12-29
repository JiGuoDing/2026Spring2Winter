"""Check one full snapshot for the 516 conflicting December anchors, reusing signed blocks."""
from anchor_locate29 import DIR,OUT as LOCATORS,select,HOME,MAP_HASH
from queue_jan_targets29 import cache,PIN
from queue_jan_read29 import cached,INDEX as PREV,ROOT as PREVROOT
from jan_extra29 import groups,cut
from jan_ranges import sha,digest,encoded,save,read,retrieve,ensure_space,now,D,P,R
from jan_repair_verify import verify_block
from jan_download29 import lock
from base import js
from archive_frame29 import HOSTS,pack
from collections import Counter
import gzip,json,time,sys,requests

TARGETS=HOME/'anchor_identity29_jan.jsonl.gz'
OUTPUT=R/'anchor_restore29.json'
STATE=R/'anchor_restore29_progress.json'
STORE=R/'anchor_restore29_storage.json'
PLAN=DIR/'plan.json.gz'
INDEX=DIR/'blocks.json'
CHECK=DIR/'checks.jsonl.gz'
RAW=DIR/'source'

def material():
    assert __debug__ and sha(TARGETS)=='dca451dcfe3706f4ea2febbc3611acda1da7e3abea1a0af2db139bda956df84e'
    assert sha(LOCATORS)=='19b77ee414d5c65cf1622fb7e83ae96bc138a43cae4a9bf573e9c374b6a1e13c'
    loc=json.loads(gzip.decompress(LOCATORS.read_bytes()))
    assert loc['script']==sha(D/'anchor_locate29.py') and loc['source']==MAP_HASH
    prev=select()
    with gzip.open(TARGETS,'rb') as f:targets={v['page_id']:v for v in map(json.loads,f)}
    assert len(targets)==len(loc['rows'])==516 and targets.keys()==prev.keys()
    blocks={}
    for x in loc['rows']:
        p=x['page_id'];t=targets[p];a=prev[p]
        assert t['title']==x['title']==a['jan_title'] and t['rev']==a['jan_rev'] and t['nbytes']==a['jan_bytes']
        assert t['ts']<'2025-02-01' and not t['redirect'] and t['wiki']
        t.update(x)
        b=blocks.setdefault((x['xml'],x['start']),dict(xml=x['xml'],source=x['source'],start=x['start'],end=x['end_inclusive'],pages=[]))
        assert b['end']==x['end_inclusive'];b['pages'].append(p)
    assert all(sha(R/(k+'.json'))==v for k,v in PIN.items())
    cache(blocks,{k:read(R/(k+'.json')) for k in PIN})
    assert sha(PREV)=='c13a1035d65c126c6598339c4c8a462f15c044b619bd65f97856af1779edccbe'
    for x in read(PREV):
        b=blocks.get((x['xml'],x['start']))
        if b is None:continue
        if 'cached' in b:assert b['sha256']==x['sha256'];continue
        b.update(cached='stable',offset=x['offset'],size=x['size'],sha256=x['sha256'],host=x['host'])
    ordered=sorted(blocks.values(),key=lambda b:(b['source'],b['start']))
    jobs=groups(dict(blocks=ordered),262144)
    return targets,blocks,jobs,encoded(dict(index=sha(LOCATORS),source=sha(TARGETS),blocks=ordered,jobs=jobs,code=sha(D/'anchor_restore29.py')))

def block_cached(b):
    if b['cached']!='stable':return cached(b)
    with (PREVROOT/(b['host']+'.bin')).open('rb') as f:
        f.seek(b['offset']);raw=f.read(b['size'])
    assert digest(raw)==b['sha256']
    return raw

def run(network):
    targets,blocks,jobs,spec=material()
    plan=gzip.compress(spec,mtime=0)
    if network:ensure_space(180);RAW.mkdir(exist_ok=True);save(PLAN,plan)
    assert PLAN.read_bytes()==plan
    stored={h:bytearray() for h in HOSTS}
    answers={};refs=[];done=0;size=0
    def process(b,raw):
        a=b['start'];u=b['end']
        assert u is None or u==a+len(raw)-1
        h=min(HOSTS,key=lambda k:len(stored[k]))
        refs.append(dict(host=h,offset=len(stored[h]),size=len(raw),sha256=digest(raw),
            start=a,xml=b['xml'],pages=b['pages'],reuse=b.get('cached')))
        stored[h].extend(raw)
        for r in verify_block(raw,{pid:targets[pid] for pid in b['pages']}):
            p=r['page_id'];assert p not in answers
            answers[p]=r
    def status(closed=False,error=None):
        if network:js(STATE,dict(utc=now(),planned=len(jobs),done=done,targets=516,examined=len(answers),
               verified=sum(a['verified'] for a in answers.values()),received=size,closed=closed,error=error,
               outside_candidates=True,draw_allowed=False,integrated=False))
    try:
        for b in blocks.values():
            if 'cached' in b:process(b,block_cached(b))
        print(now(),'reuse',len(refs),len(answers),'requests',len(jobs),flush=True);status()
        totals={}
        with requests.Session() as c:
            for i,job in enumerate(jobs):
                p=RAW/('%04d'%i);proof=p.with_suffix('.json')
                if not proof.exists():
                    if not network:raise ValueError('not complete')
                    for n in range(5):
                        try:raw,m=retrieve(c,job['xml'],job['start'],job['end']);break
                        except (requests.RequestException,OSError):
                            if n==4:raise
                            time.sleep(3*2**n)
                    save(p,raw);save(proof,encoded(dict(job=digest(encoded(job)),meta=m,sha256=digest(raw))))
                    time.sleep(.35)
                raw=p.read_bytes();d=read(proof);m=d['meta']
                assert d['job']==digest(encoded(job)) and d['sha256']==digest(raw)
                assert m['start']==job['start'] and m['end']==(job['end'] if job['end'] is not None else m['length']-1)
                assert totals.setdefault(job['xml'],m['length'])==m['length'] and len(raw)==m['bytes']==m['end']-m['start']+1
                for a,chunk,ids in cut(raw,job):
                    b=blocks[job['xml'],a];assert ids==b['pages'] and 'cached' not in b
                    process(b,chunk)
                done+=1;size+=len(raw)
                if done%10==0 or done==len(jobs):status();print(now(),done,len(jobs),len(answers),flush=True)
        assert answers.keys()==targets.keys() and len(refs)==len(blocks)
        payload=gzip.compress(b''.join(encoded(answers[k]) for k in sorted(answers)),mtime=0)
        doc=dict(plan=sha(PLAN),targets=516,blocks=len(refs),cached=sum(bool(r['reuse']) for r in refs),
            verified=sum(v['verified'] for v in answers.values()),reasons=Counter(v['reason'] for v in answers.values()),
            same_event_digest=sum(v['event_digest_verified'] for v in answers.values()),requests=done,received=size,
            details_sha256=digest(payload),index_sha256=digest(encoded(refs)),by_host={h:len(v) for h,v in stored.items()},
            outside_candidates=True,integrated=False,draw_allowed=False,limits='Exact January snapshot only. Does not prove survival at opening.')
        for path,data in [(INDEX,encoded(refs)),(CHECK,payload),(OUTPUT,encoded(doc))]+[(DIR/(h+'.bin'),bytes(v)) for h,v in stored.items()]:
            if network:save(path,data)
            assert sha(path)==digest(data)
        common=[LOCATORS,TARGETS,OUTPUT,PLAN,INDEX,CHECK,D/'anchor_restore29.py',D/'anchor_locate29.py',D/'jan_repair_verify.py']
        hosts={}
        for h in HOSTS:
            files={x.name:x for x in common+[DIR/(h+'.bin')]}
            hosts[h]=pack(h,'anchor_restore29',files,network and not STORE.exists())
        ack=dict(hosts=hosts,draw_allowed=False,integrated=False)
        if network:save(STORE,encoded(ack))
        assert read(STORE)==ack
        status(True);print(now(),sha(STORE),doc['reasons'])
    except Exception as e:
        status(error=type(e).__name__+' '+str(e)[:160]);raise
if __name__=='__main__':
    with lock('anchor_restore29'):run(sys.argv[1:]==['--follow'])
