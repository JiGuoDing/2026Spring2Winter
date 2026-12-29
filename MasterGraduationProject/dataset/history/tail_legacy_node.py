"""Read the two signed zlib indexes on gpu05. Return all tied opening rows, without text."""
from node_audit import BASE,ROOT,digest
from redirect_source import classify
import gzip,hashlib,sqlite3,zlib,socket,sys,json

def stream(ack,rule):
    assert socket.gethostname()=='gpu05' and ack['host']=='gpu05'
    assert digest(ROOT/'control'/'redirect_source.py')==rule
    assert (BASE/ack['manifest']).read_text().splitlines()==[h+'  '+k for k,h in sorted(ack['hashes'].items())]
    for name,h in ack['hashes'].items():
        path=BASE/name
        assert path.resolve()==path and path.parent==ROOT/'legacy' and digest(path)==h
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',mtime=0) as out:
        for name in sorted(k for k in ack['hashes'] if k.endswith('.sqlite')):
            c=sqlite3.connect((BASE/name).as_uri()+'?mode=ro&immutable=1',uri=True)
            c.execute('pragma query_only=on')
            c.execute('pragma temp_store=memory')
            for row in c.execute("""select r.page,r.rev,r.ts,r.parent,r.bytes,r.status,r.digest,b.body
              from revision r left join content b on b.digest=r.digest
              join (select page,max(ts) ts from revision where ts<'2025-02-01' group by page) a
              on r.page=a.page and r.ts=a.ts order by r.page,r.rev"""):
                *vals,body=row
                n,status,h=vals[4:7]
                kind='missing'
                if status in ('ok','empty'):
                    raw=zlib.decompress(body)
                    assert len(raw)==n and int(hashlib.sha1(raw).hexdigest(),16)==int(h,36)
                    kind=classify(raw.decode('utf8'))[0]
                vals.append(kind)
                out.write(('\t'.join('' if t is None else str(t) for t in vals)+'\n').encode())
            c.close()
