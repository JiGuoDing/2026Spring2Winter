"""Read-only cross-check over completed remote shards. Read one actual application snapshot per pack."""
from pack_history import *
import base64
def examine(job):
    p=ROOT/'shards'/job
    proofs=list(ROOT.glob('UPLOAD_SHA256_*_body_'+job+'.txt'))
    if not proofs:return None
    assert len(proofs)==1
    subprocess.run(['sha256sum','-c','--quiet',str(proofs[0])],cwd=str(BASE),check=True)
    spec=json.loads((ROOT/'inputs'/(job+'.json')).read_bytes())
    stats=json.loads((p/'stats.json').read_bytes())
    assert stats['sha256']==spec['sha256'] and spec['host']==socket.gethostname()
    assert digest(ROOT/'inputs'/spec['file'])==spec['sha256']
    c=sqlite3.connect((p/'index.sqlite').as_uri()+'?mode=ro&immutable=1',uri=True)
    x=c.execute("""select page,rev,ts,bytes,digest,offset,block from revision r where ts<'2025-02-01'
        and status='ok' and kind='no_directive'
        and not exists(select 1 from revision z where z.page=r.page and z.rev<>r.rev and z.ts>=r.ts and z.ts<'2025-02-01')
        order by page,ts desc limit 1""").fetchone()
    pid,rev,ts,n,h,pos,bid=x
    address,clen,rlen,checksum=c.execute('select addr,compressed,raw,sha256 from block where id=?',(bid,)).fetchone()
    with (p/'body.zst').open('rb') as f:
        f.seek(address)
        raw=codec(f.read(clen),rlen)
    assert hashlib.sha256(raw).hexdigest()==checksum
    body=raw[pos:pos+n]
    assert len(body)==n and int(hashlib.sha1(body).hexdigest(),16)==int(h,36)
    assert classify(body.decode())[0]=='no_directive'
    assert c.execute('select count(*) from revision').fetchone()[0]==stats['counts']['total']-stats['counts']['future']
    c.close()
    return dict(**spec,counts=stats['counts'],receipt=proofs[0].name,
      proof_sha256=digest(proofs[0]),probe=dict(page=pid,rev=rev,ts=ts,digest=h,bytes=n),
      shard_bytes=sum(f.stat().st_size for f in p.iterdir()),opening=base64.b64encode((p/'opening.tsv.gz').read_bytes()).decode())
if __name__=='__main__':print(json.dumps([examine(job) for job in sys.argv[1:]]))
