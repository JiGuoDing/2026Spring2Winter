"""Sequential text pack for verified historical bodies. Catalog enforces as-of visibility."""
from base import *
import gzip,zlib,struct,sqlite3
folder=P/'text'
index=folder/'body_index.sqlite'
blob=folder/'body.pack'
def build():
    meta=json.loads((folder/'articles.json').read_bytes())
    src=folder/'articles.gz'
    assert sha(src)==meta['sha256']
    ensure_space()
    idx=index.with_suffix('.building')
    if index.exists() or idx.exists() or blob.exists():raise FileExistsError(index)
    c=sqlite3.connect(idx)
    c.execute('create table entry(digest text primary key, pos integer,n integer)')
    n=0
    with gzip.open(src,'rb') as stream,blob.open('xb') as out:
        while header:=stream.read(5):
            k,length=struct.unpack('!BI',header)
            digest=stream.read(k).decode()
            raw=stream.read(length)
            assert len(raw)==length and int(hashlib.sha1(raw).hexdigest(),16)==int(digest,36)
            data=zlib.compress(raw,2)
            c.execute('insert into entry values(?,?,?)',(digest,out.tell(),len(data)))
            out.write(data)
            n+=len(raw)
    assert n==meta['raw_bytes'] and c.execute('select count(*) from entry').fetchone()[0]==meta['distinct']
    c.commit()
    c.close()
    idx.rename(index)
    print(meta,flush=True)
def get(digest):
    c=sqlite3.connect(index.as_uri()+'?mode=ro',uri=True)
    try:row=c.execute('select pos,n from entry where digest=?',(digest,)).fetchone()
    finally:c.close()
    if not row:raise LookupError(digest)
    with blob.open('rb') as src:
        src.seek(row[0])
        raw=zlib.decompress(src.read(row[1]))
    if int(hashlib.sha1(raw).hexdigest(),16)!=int(digest,36):raise IOError('wrong document')
    return raw.decode()
if __name__=='__main__':build()
