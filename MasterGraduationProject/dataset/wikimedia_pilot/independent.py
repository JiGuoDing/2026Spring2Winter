"""Second pass directly from monthly archives. Use bzip2 file iteration and separate selection."""
from extract import P,fresh
import bz2,sys,json
def parse(m):
    p=P/({'01':'jan','02':'feb'}[m]+'.tsv.bz2')
    d=fresh(P/('reference'+m+'.db'))
    d.execute('create table raw(seq integer primary key, ts text,kind text,page int,title text,ns int,rev int,parent int,bytes int,digest text,created text)')
    with bz2.open(p) as f:
        for i,line in enumerate(f,1):
            if m=='02' and line.split(b'\t',5)[4]>=b'2024-02-01 06':continue
            v=line.rstrip(b'\n').split(b'\t')
            if v[2] in [b'page',b'revision'] and v[4] and v[28]:
                n=int(v[28])
                if 10<=n<355 or 75_901_582<=n<75_994_486:
                    a=[s.decode() for s in v]
                    d.execute('insert into raw values(?,?,?,?,?,?,?,?,?,?,?)',(i,a[4].split('.')[0],a[3] if a[2]=='page' else 'rev',n,a[29],a[31] or None,a[60] or 0,a[61] or 0,a[65] or -1,a[67],a[37].split('.')[0]))
    d.commit()
    print(m,i,d.execute('select count(*) from raw').fetchone())
if __name__=='__main__':parse(sys.argv[1])
