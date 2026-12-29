"""Run on the archive host. Export distinct 97-day text blobs with lengths."""
import sqlite3,hashlib,zlib,struct,gzip,json,os
from pathlib import Path
def export():
    dest=Path("articles.gz")
    assert not dest.exists()
    seen=set()
    n=0
    with gzip.open("articles.gz.part","xb",compresslevel=3) as f:
        paths=sorted(Path('.').glob('*.7z.sqlite'))
        assert len(paths)==2
        for p in paths:
            c=sqlite3.connect('file:'+p.name+'?mode=ro',uri=True)
            for digest,body in c.execute("""select digest,body from content where digest in
              (select digest from revision where ts>='2024-12-01' and ts<'2025-03-08')"""):
                if digest in seen:continue
                raw=zlib.decompress(body)
                assert int(digest,36)==int(hashlib.sha1(raw).hexdigest(),16)
                seen.add(digest)
                n+=len(raw)
                f.write(struct.pack('!BI',len(digest),len(raw))+digest.encode()+raw)
            c.close()
    os.rename("articles.gz.part",dest)
    h=hashlib.sha256()
    with dest.open('rb') as src:
        for b in iter(lambda:src.read(1048576),b''):h.update(b)
    result=dict(sha256=h.hexdigest(),distinct=len(seen),raw_bytes=n,compressed=dest.stat().st_size)
    Path('articles.json').write_text(json.dumps(result))
    print(result)
if __name__=='__main__':export()
