"""New, isolated tail queue. Neither promotion nor an eligibility decision."""
import base64,collections,concurrent.futures as cf,gzip,hashlib,json,os,shlex,subprocess,sys,threading,time
from base import P,D,R,sha,source,valid,rows,now,js
from land import remote,ROOT
from tail_acquire import pending,PINS
import py7zr

HOME=P/'tail29'
CONTROLS={f:sha(D/f) for f in ['node_audit.py','pack_history.py','redirect_source.py']}
CODE=(D/'tail_node.py').read_text(encoding='utf8')
PREFIX='phase2_20261225/'
HOSTS=('gpu04','gpu05')

def plan():
    seq=pending()
    files={r['file']:r for r in rows(R/'annual_archive_routes.csv')}
    roots=[r for r in files.values() if r['kind']=='range']
    items=[]
    for i,r in enumerate(seq,1):
        f=files[r['file']]
        lo,hi=map(int,[f['start_page'],f['end_page']])
        root,=[e for e in roots if int(e['start_page'])<=lo and hi<=int(e['end_page'])]
        items.append(dict(job=f'tail29_{i:03}',file=r['file'],bytes=int(r['bytes']),sha256=r['official_sha256'],
            lo=lo,hi=hi,root=root['file'],kind=f['kind']))
    splits={r['root'] for r in items if r['kind']=='revision_piece'}
    old={r['file']:r for r in json.loads((R/'catalog_xml3108_months18.json').read_bytes())['routes']}
    assigned={k:v['host'] for k,v in old.items() if k in splits}
    assert len(assigned)==1 and list(assigned.values())==['gpu05']
    # Keep all related archives on one host. Earlier snapshots use more space
    # on gpu04. Bias new bytes to gpu05 and distribute small files as well.
    weights=collections.Counter()
    for r in items: weights[r['root']]+=r['bytes']
    assert len(weights)==84
    placed=collections.Counter()
    for k in sorted(weights,key=lambda k:(-weights[k],k)):
        if k not in assigned:assigned[k]='gpu04' if placed['gpu04']*3<placed['gpu05'] else 'gpu05'
        placed[assigned[k]]+=weights[k]
    for r in items:
        r['host']=assigned[r['root']]
        if r['kind']=='range':r['kind']='overlap' if r['root'] in splits else 'independent'
    assert collections.Counter(r['kind'] for r in items)==dict(independent=25,overlap=58,revision_piece=256)
    return items

def metadata(r):
    p=source(r['file'])
    if not valid(p,dict(bytes=r['bytes'],official_sha256=r['sha256'])):raise ValueError('invalid source '+r['file'])
    with py7zr.SevenZipFile(p) as z:
        a=z.header.main_streams
        single,=z.list()
        packed,=a.packinfo.packsizes
        folder,=a.unpackinfo.folders
        coder,=folder.coders
        assert a.packinfo.packpos==0 and coder['method']==b'!' and 0<single.uncompressed<50*10**9
        prop,=coder['properties']
        assert prop<30 and 32+packed<p.stat().st_size
        return dict(r,dict_size=(2+(prop&1))<<(prop//2+11),packed=packed,raw=single.uncompressed,control=CONTROLS)

def check(spec,rec,data):
    assert rec['state']=='verified' and spec==rec['spec']
    job=spec['job']
    expect=PREFIX+'shards/'+job+'/'
    assert rec['receipt'].endswith('_body_'+job+'.txt') and rec['input_receipt'].endswith('_source_'+job+'.txt')
    assert rec['input_hashes']=={PREFIX+'inputs/'+spec['file']:spec['sha256'],
                PREFIX+'inputs/'+job+'.json':hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()}
    hashes=rec['hashes']
    assert set(hashes)=={expect+f for f in ['body.zst','index.sqlite','stats.json','opening.tsv.gz']}
    raw=''.join(hashes[k]+'  '+k+'\n' for k in sorted(hashes)).encode()
    assert hashlib.sha256(raw).hexdigest()==rec['proof_sha256']
    assert hashlib.sha256(data).hexdigest()==hashes[expect+'opening.tsv.gz']
    cnt=rec['counts']
    assert cnt['total']==cnt.get('future',0)+sum(cnt.get(k,0) for k in ('ok','empty','missing','inconsistent'))
    assert bool(rec['probe'])==bool(cnt.get('ok'))
    n=0
    prev=(0,0)
    for line in gzip.decompress(data).decode().splitlines():
        page,rev,ts,*extras=line.split('\t')
        assert len(extras)==5 and spec['lo']<=int(page)<=spec['hi'] and ts<'2025-02-01'
        assert (int(page),int(rev))>prev
        prev=(int(page),int(rev))
        n+=1
    assert n==cnt.get('opening_rows',0)
    return rec

def verify_saved(r):
    job=r['job']
    rec=json.loads((HOME/(job+'.proof')).read_bytes())
    spec=rec['spec']
    assert all(spec[k]==v for k,v in r.items()) and spec['control']==CONTROLS
    return check(spec,rec,(HOME/(job+'.tsv.gz')).read_bytes())

def invoke(spec,mode):
    host=spec['host']
    cmd=(f'cd {ROOT}/control && nice -n 15 python3 -B -c '+shlex.quote(CODE)
           +' '+shlex.quote(json.dumps(spec,sort_keys=True))+' '+mode)
    data=source(spec['file']).read_bytes() if mode=='launch' else b''
    return json.loads(remote(host,cmd,input=data,stdout=subprocess.PIPE,timeout=240).stdout)

def save(path,raw):
    if path.exists():
        if path.read_bytes()!=raw:raise RuntimeError('conflicting proof '+path.name)
        return
    tmp=path.with_suffix(path.suffix+'.'+str(os.getpid())+'.tmp')
    with tmp.open('xb') as f:f.write(raw)
    tmp.rename(path)

def once(r,locks,channels):
    job=r['job']
    host=r['host']
    spec=metadata(r)
    launched=False
    errors=0
    for _ in range(200):
        try:
            if not launched:
                with locks[host],channels[host]:
                    reply=invoke(spec,'launch')
            else:
                with channels[host]:
                    reply=invoke(spec,'poll')
        except (subprocess.TimeoutExpired,subprocess.CalledProcessError,json.JSONDecodeError) as e:
            if isinstance(e,subprocess.CalledProcessError) and e.returncode!=255:
                raise RuntimeError('remote validation failed '+job) from None
            errors+=1
            if errors>6:raise RuntimeError('repeated interruption '+job) from None
            print(now(),'retry',job,errors,flush=True)
            time.sleep(14)
            continue
        state=reply['state']
        if state=='verified':
            data=base64.b64decode(reply.pop('opening'),validate=True)
            check(spec,reply,data)
            save(HOME/(job+'.tsv.gz'),data)
            save(HOME/(job+'.proof'),json.dumps(reply,sort_keys=True,indent=2).encode())
            return verify_saved(r)
        assert state in ('started','busy')
        if state=='started':print(now(),host,job,'started',reply['pid'],flush=True)
        time.sleep(43 if not launched else 20)
        launched=True
    raise RuntimeError('poll limit '+job)

def start(limit):
    from extend_bodies import available_workers
    capacity=available_workers()
    limits={'gpu04':min(7,capacity),'gpu05':min(11,capacity)}
    routing=plan()
    refs=dict(pins=PINS,code={f:sha(D/f) for f in ('tail_acquire.py','tail_stage.py','tail_node.py')},
              control=CONTROLS,items=routing,integrated=False)
    save(R/'tail_placement3108.json',json.dumps(refs,sort_keys=True,indent=2).encode())
    locks={h:threading.Lock() for h in HOSTS}
    channels={h:threading.BoundedSemaphore(2) for h in HOSTS}
    waiting=[]
    active={}
    passed={}
    failed={}
    for r in routing[:limit]:
        if (HOME/(r['job']+'.proof')).exists():passed[r['job']]=verify_saved(r)
        else:waiting.append(r)
    def report():
        counts=collections.Counter()
        for rec in passed.values():counts.update(rec['counts'])
        js(R/'tail_stage_progress.json',dict(utc=now(),planned=limit,verified=len(passed),
            completed=sorted(passed),running=sorted(r['job'] for r in active.values()),waiting=len(waiting),
            by_kind=collections.Counter(v['spec']['kind'] for v in passed.values()),counts=counts,
            placement_sha256=sha(R/'tail_placement3108.json'),failures=failed,integrated=False))
    with cf.ThreadPoolExecutor(max_workers=sum(limits.values())) as pool:
        last=time.monotonic()
        while active or waiting:
            counts=collections.Counter(r['host'] for r in active.values())
            for r in waiting[:]:
                if len(failed)>=2:break
                host=r['host']
                if counts[host]>=limits[host] or not source(r['file']).is_file():continue
                active[pool.submit(once,r,locks,channels)]=r
                counts[host]+=1
                waiting.remove(r)
            report()
            if not active:
                if len(failed)>=2 or time.monotonic()-last>1200:break
                time.sleep(8)
                continue
            finished,_=cf.wait(active,timeout=8,return_when=cf.FIRST_COMPLETED)
            for t in finished:
                job=active.pop(t)['job']
                last=time.monotonic()
                try:
                    passed[job]=t.result()
                    print(now(),job,'verified',len(passed),flush=True)
                except Exception as e:
                    failed[job]=type(e).__name__+' '+str(e)[:150]
                    print(now(),job,'failed',failed[job],flush=True)
        report()
    if failed or waiting or len(passed)!=limit:raise RuntimeError('incomplete, inspect tail_stage_progress.json')
    print(now(),'closed',len(passed))

if __name__=='__main__':
    if sys.argv[1:] in (['--run'],['--pilot']):
        import msvcrt
        HOME.mkdir(exist_ok=True)
        with (HOME/'queue.lock').open('a+b') as guard:
            guard.seek(0);msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
            start(339 if sys.argv[1]=='--run' else 4)
    else:
        items=plan()
        print(collections.Counter(r['host'] for r in items))
        for h in HOSTS:print(h,sum(r['bytes'] for r in items if r['host']==h))
