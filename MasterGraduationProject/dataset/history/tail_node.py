"""Bounded intake / detached pack_history / independent proof on a project host (Python 3.8)."""
from node_audit import *
import base64,sqlite3

def audit(path, spec):
    job=spec['job']
    proofs=list(ROOT.glob('UPLOAD_SHA256_*_body_'+job+'.txt'))
    if len(proofs)!=1: raise ValueError('missing proof: '+job)
    rec=proofs[0]
    names=['body.zst','index.sqlite','opening.tsv.gz','stats.json']
    assert set(p.name for p in path.iterdir())==set(names)
    sums={str((path/f).relative_to(BASE)):digest(path/f) for f in names}
    assert rec.read_text().splitlines()==[sums[k]+'  '+k for k in sorted(sums)]
    assert digest(ROOT/'inputs'/spec['file'])==spec['sha256']
    st=json.loads((path/'stats.json').read_bytes())
    assert st['sha256']==spec['sha256'] and st['source']==spec['file']
    cnt=st['counts']
    retained=cnt['total']-cnt.get('future',0)
    assert retained==sum(cnt.get(k,0) for k in ('ok','empty','missing','inconsistent'))
    assert cnt['pages']>0 and cnt['total']>0 and cnt['packed_text']==(path/'body.zst').stat().st_size
    if spec['kind']=='revision_piece': assert cnt['pages']==1
    c=sqlite3.connect((path/'index.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    n,lo,hi,latest=c.execute('select count(*),min(page),max(page),max(ts) from revision').fetchone()
    assert n==retained and (not n or (spec['lo']<=lo<=hi<=spec['hi'] and latest<'2025-03-08'))
    q=c.execute("select page,rev,ts,bytes,digest,offset,block,kind from revision where status='ok' order by rev limit 1").fetchone()
    probe=None
    if q:
        from pack_history import codec,classify
        page,rev,ts,length,h,pos,bid,kind=q
        addr,clen,rlen,checksum=c.execute('select addr,compressed,raw,sha256 from block where id=?',(bid,)).fetchone()
        with (path/'body.zst').open('rb') as f:
            f.seek(addr)
            raw=codec(f.read(clen),rlen)
        assert hashlib.sha256(raw).hexdigest()==checksum
        body=raw[pos:pos+length]
        assert length>0 and len(body)==length and int(hashlib.sha1(body).hexdigest(),16)==int(h,36)
        assert classify(body.decode())[0]==kind
        probe=dict(page=page,rev=rev,ts=ts,digest=h,bytes=length,kind=kind)
    else:assert cnt.get('ok',0)==0
    c.close()
    return dict(state='verified',spec=spec,counts=cnt,receipt=rec.name,hashes=sums,probe=probe,
                proof_sha256=digest(rec),shard_bytes=sum(f.stat().st_size for f in path.iterdir()),
                opening=base64.b64encode((path/'opening.tsv.gz').read_bytes()).decode())

def dispatch(spec, action):
    preflight()
    assert __debug__ and Path.cwd()==ROOT/'control'
    assert spec['host']==socket.gethostname() and action in ('launch','poll')
    job=spec['job']
    assert re.fullmatch('tail29_[0-9]{3}',job) and 1<=int(job[-3:])<=339
    assert re.fullmatch(r'enwiki-2026-12-01-p\d+(?:p\d+|r\d+r\d+)\.xml\.7z',spec['file'])
    for name,h in spec['control'].items():
        assert name in ('node_audit.py','pack_history.py','redirect_source.py') and digest(Path(name))==h
    inputs=ROOT/'inputs'
    path=ROOT/'shards'/job
    logs=ROOT/'decoder_receipts'
    guard=logs/(job+'.lock')
    log=logs/(job+'.log')
    src=inputs/spec['file']
    meta=inputs/(job+'.json')
    assert all(p.resolve()==p for p in (path,guard,log,src,meta))
    with guard.open('ab') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return dict(state='busy')
        label='source_'+job
        receipts=list(ROOT.glob('UPLOAD_SHA256_*_'+label+'.txt'))
        if not receipts:
            assert action=='launch' and not path.exists() and not log.exists()
            if not src.exists():
                tmp=src.with_name(job+'.partial.'+str(os.getpid()))
                raw=sys.stdin.buffer.read(spec['bytes']+1)
                if len(raw)!=spec['bytes']:raise EOFError('incomplete input')
                assert hashlib.sha256(raw).hexdigest()==spec['sha256']
                with tmp.open('xb') as out:
                    out.write(raw);out.flush();os.fsync(out.fileno())
                os.link(tmp,src)
            assert digest(src)==spec['sha256'] and src.stat().st_size==spec['bytes']
            if not meta.exists():
                with meta.open('xb') as f:f.write(json.dumps(spec,sort_keys=True).encode())
            assert json.loads(meta.read_bytes())==spec
            ack=record(label,[src,meta],'年度目录扣除原 3110 件后的完整差集','跨卷按来源分开保存，未写入旧总体')
            receipts=[BASE/ack['manifest']]
        assert len(receipts)==1 and json.loads(meta.read_bytes())==spec
        hashes={str(src.relative_to(BASE)):spec['sha256'],str(meta.relative_to(BASE)):digest(meta)}
        assert receipts[0].read_text().splitlines()==[hashes[k]+'  '+k for k in sorted(hashes)]
        if list(ROOT.glob('UPLOAD_SHA256_*_body_'+job+'.txt')):
            return dict(audit(path,spec),input_receipt=receipts[0].name,input_hashes=hashes)
        if path.exists() or log.exists():raise RuntimeError('unclosed shard, inspect '+job)
        assert action=='launch'
        with log.open('xb') as out:
            p=subprocess.Popen([sys.executable,'-B','pack_history.py',job],
                stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True,
                pass_fds=(lock.fileno(),))
        return dict(state='started',pid=p.pid,source_receipt=receipts[0].name)

if __name__=='__main__':
    print(json.dumps(dispatch(json.loads(sys.argv[1]),sys.argv[2])),flush=True)
