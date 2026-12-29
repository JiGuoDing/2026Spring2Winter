from rules import *
from extract import fresh
if __name__=='__main__':
    fixtures()
    dst=fresh(P/'bodies.db')
    dst.execute('create table doc(page int,rev integer primary key,ts text,parent int,status text,n int,alt int,sz int,hash text)')
    stats=Counter()
    for i in (0,1):
        for p,r,t,a,s,b in ro(P/f'xml{i}.db').execute('select * from xml'):
            n=m=l=h=None
            if b is not None:
                n=refs(b);m=recount(b);l=len(b.encode());h=str(int(hashlib.sha1(b.encode()).hexdigest(),16))
                if n!=m:stats['diff']+=1
                if n in (8,9,10):stats[n]+=1
            stats[s]+=1
            dst.execute('insert into doc values(?,?,?,?,?,?,?,?,?)',(p,r,t.replace('T',' ')[:19],a,s,n,m,l,h))
    dst.commit()
    print(stats);write(P/'bodies.json',stats)
