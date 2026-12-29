"""Bounded coverage expansion after the first 12. Not a page sample. No duplicate writers."""
from expand_nodes import *
from placement import host_for
from collections import Counter
import fetch,base64,threading
_uploads={host:threading.Lock() for host in ('gpu04','gpu05')}
_sessions={host:threading.BoundedSemaphore(2) for host in _uploads}

# A long-lived Windows SSH client can remain open after a completed decoder
# has exited. Submit once and collect the signed result via short SSH calls.
_decoder_status=r"""
from node_audit import *
key,host,script_hash,source_hash,mode=sys.argv[1:]
assert socket.gethostname().split('.')[0]==host and re.fullmatch('p[1-9][0-9]{2,3}',key)
assert 637<=int(key[1:])<=3108
if int(key[1:])<=900:assert host==('gpu04' if int(key[1:])%2 else 'gpu05')
assert Path.cwd()==ROOT/'control' and digest(Path('pack_history.py'))==script_hash
preflight()
spec=ROOT/'inputs'/(key+'.json')
meta=json.loads(spec.read_bytes())
assert meta['host']==host and meta['job']==key and meta['sha256']==source_hash
dest=ROOT/'shards'/key
logs=ROOT/'decoder_receipts'
logs.mkdir(exist_ok=True)
log=logs/(key+'.log')
assert log.resolve()==log
with spec.open('rb') as guard:
    try:fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        print('busy')
        sys.exit()
    proofs=list(ROOT.glob('UPLOAD_SHA256_*_body_'+key+'.txt'))
    if proofs:
        assert len(proofs)==1
        print('ready')
    elif dest.exists() or log.exists():
        raise RuntimeError('incomplete detached shard: inspect '+key)
    elif mode=='launch':
        with log.open('xb') as out:
            proc=subprocess.Popen([sys.executable,'-B','pack_history.py',key],
                stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,
                start_new_session=True,pass_fds=(guard.fileno(),))
        print('started',proc.pid)
    else:print('absent')
"""

def launch_and_collect(host,m):
    job=m['job']
    assert host_for(int(job[1:]),m['sha256'])==host
    command=f"cd {ROOT}/control && nice -n 15 python3 -B - {job} {host} {sha(D/'pack_history.py')} {m['sha256']} "
    mode='launch'
    for attempt in range(90):
        try:
            with _sessions[host]:
                state=remote(host,command+mode,input=_decoder_status.encode(),stdout=subprocess.PIPE,timeout=90).stdout.decode().strip()
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as e:
            if isinstance(e,subprocess.CalledProcessError) and e.returncode!=255:raise
            # The lock and signed receipt are checked on every connection,
            # even when the launch acknowledgement was lost.
            time.sleep(12)
            continue
        if state=='ready':
            from resume_body_jobs import wait_job
            with _sessions[host]:
                wait_job(int(job[1:]))
            if not (home/(job+'.proof')).is_file():raise RuntimeError('receipt missing '+job)
            return
        if state.startswith('started '):
            print(f'{now()} submitted {host} {job} {state}',flush=True)
        elif state!='busy':raise RuntimeError('unexpected worker state '+job+' '+state)
        mode='poll'
        time.sleep(60 if attempt==0 else 15)
    raise TimeoutError('worker confirmation '+job)
def plan():
    existing=json.loads((R/'shard_catalog.json').read_bytes())
    skip={x['file'] for x in existing['routes']}
    excluded=existing['revision_pieces_pending']
    rows_in=[r for r in rows(R/'annual_archive_routes.csv') if r['kind']=='range' and
        r['file'] not in skip and int(r['candidate_ids']) and not any(
        int(r['start_page'])<=p<=int(r['end_page']) for p in excluded)]
    # Spread work across 24 contiguous groups of archives. No conditioning on subsequent queries.
    officials={r['file']:r for r in inventory() if r.get('kind')=='text'}
    choices=[rows_in[(2*j+1)*len(rows_in)//48] for j in range(24)]
    assert len({x['file'] for x in choices})==24
    return [officials[x['file']] for x in choices]
def prepare_input(i,r):
    """Verify and land just the pinned source. Do not run a decoder here."""
    host=host_for(i+1,r['official_sha256'])
    job=f'p{i+1:02}'
    assert valid(source(r['file']),r)
    m=metadata(i,r,host)
    tmp=home/(job+'.json')
    if not tmp.exists():js(tmp,m)
    assert json.loads(tmp.read_bytes())==m
    label='source_'+job
    marker=P/'logs'/(host+'_'+label+'.json')
    if not marker.exists():
        sender=send
        if i+1>=157:
            from resume_rosters import transfer
            sender=transfer
        with _uploads[host]:
            sender(host,label,{'inputs/'+r['file']:source(r['file']),'inputs/'+tmp.name:tmp})
    return signed_input(i,r)

def signed_input(i,r):
    """Bind the remote copy to the exact header and archive already uploaded."""
    host=host_for(i+1,r['official_sha256'])
    job=f'p{i+1:02}'
    tmp=home/(job+'.json')
    m=json.loads(tmp.read_bytes())
    expected=(host,job,r['file'],r['official_sha256'],int(r['bytes']))
    if (m['host'],m['job'],m['file'],m['sha256'],m['bytes'])!=expected:
        raise ValueError('source metadata mismatch '+job)
    ack=json.loads((P/'logs'/(host+'_source_'+job+'.json')).read_bytes())
    if ack['host']!=host or ack['hashes']!={
        'phase2_20261225/inputs/'+r['file']:m['sha256'],
        'phase2_20261225/inputs/'+tmp.name:sha(tmp)}:
        raise ValueError('source receipt mismatch '+job)
    return m

def process_one(i,r):
    job=f'p{i+1:02}'
    proof=home/(job+'.proof')
    if proof.exists():return
    # Only a closed decoder receipt can avoid rereading the entire local
    # archive. inspect_node checks the actual remote archive and all four
    # outputs before the local proof is accepted.
    closed=(home/(job+'.done')).is_file()
    m=signed_input(i,r) if i+1>=709 and closed else prepare_input(i,r)
    host=m['host']
    if i+1>=637 and '--after-catalog' in sys.argv and not (home/(job+'.done')).exists():
        launch_and_collect(host,m)
        return
    for retry in range(3):
        try:
            process(host,m)
            break
        except subprocess.CalledProcessError as e:
            if e.returncode!=255 or retry==2:raise
            time.sleep(15)
            remote(host,f'test ! -e {ROOT}/shards/{job}')
    cmd=f'cd {ROOT}/control && nice -n 12 python3 -B - '+job
    rec,=json.loads(remote(host,cmd,input=(D/'inspect_node.py').read_bytes(),stdout=subprocess.PIPE,timeout=240).stdout)
    assert all(rec[k]==v for k,v in m.items())
    raw=base64.b64decode(rec.pop('opening'),validate=True)
    dest=home/(job+'.tsv.gz')
    if not dest.exists():
        with dest.open('xb') as w:w.write(raw)
    done=json.loads((home/(job+'.done')).read_bytes())
    assert done['summary']==rec['counts'] and sha(dest)==done['ack']['hashes'][f'phase2_20261225/shards/{job}/opening.tsv.gz']
    js(proof,rec)
def run():
    seq=plan()
    info=[dict(job=f'p{i+1:02}',host='gpu04' if i%2==0 else 'gpu05',file=r['file'],sha256=r['official_sha256'],
               bytes=int(r['bytes'])) for i,r in enumerate(seq,12)]
    f=R/'next_archives.json'
    if not f.exists():js(f,info)
    assert json.loads(f.read_bytes())==info
    if '--run' not in sys.argv:return
    failures={}
    def report():
        checked=[json.loads((home/(m['job']+'.proof')).read_bytes()) for m in info if (home/(m['job']+'.proof')).exists()]
        counts=Counter()
        for rec in checked:counts.update(rec['counts'])
        js(R/'next_archive_progress.json',dict(utc=now(),planned=len(seq),verified=len(checked),counts=counts,
                  checked=[x['job'] for x in checked],failures=failures,published_in_catalog=False))
    report()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs={}
        for i,r in enumerate(seq,12):
            host=info[i-12]['host']
            if host in jobs:
                idx,task=jobs.pop(host)
                try:task.result()
                except Exception as e:failures[idx]=str(e)[:320]
                report()
            if len(failures)>=3:break
            fetch.run([r])
            jobs[host]=(info[i-12]['job'],pool.submit(process_one,i,r))
        for idx,task in jobs.values():
            try:task.result()
            except Exception as e:failures[idx]=str(e)[:320]
            report()
    if failures:raise RuntimeError(failures)
if __name__=='__main__':run()
