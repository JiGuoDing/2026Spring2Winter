"""Cutoff-only English token search. FTS5 candidates, deterministic TF descending, page ascending."""
from rules import *
from extract import fresh
from collections import defaultdict
import sys,time
WORDS=('london','history','university')
def run(dst):
    d=ro(dst/'lab.db');db=fresh(dst/'fts.db')
    hits=defaultdict(Counter);stats={};seen=set()
    for z in [0,1]:
        for p,r,b in ro(P/f'xml{z}.db').execute('select page,rev,body from xml where body is not null'):
            if not d.execute('select 1 from pages where m in (0,30,60,90,180,210,240,270) and p=? and r=? and n is not null limit 1',(p,r)).fetchone():continue
            assert r not in seen;seen.add(r)
            # FTS and direct scanner both use maximal [A-Za-z0-9]+ tokens.
            for word in WORDS:
                n=len(re.findall('(?<![A-Za-z0-9])'+word+'(?![A-Za-z0-9])',b,re.I|re.ASCII))
                if n:hits[word][r]=n
    def get(m,w):
        return sorted([(p,b.split().count(w)) for p,b in db.execute(f'select rowid,b from s{m} where s{m} match ?',(w,))],key=lambda x:(-x[1],x[0]))
    saved={}
    for m in POINTS:
        start=time.perf_counter()
        available={p:(r,c) for p,r,c in d.execute("select p,r,edits from pages where m=? and state='visible' and n is not null",(m,))}
        db.execute(f'create virtual table s{m} using fts5(b)')
        for i in (0,1):
            def source():
                for p,r,b in ro(P/f'xml{i}.db').execute('select page,rev,body from xml where body is not null'):
                    if p in available and available[p][0]==r:yield p,re.sub('[^A-Za-z0-9]+',' ',b).lower()
            db.executemany(f'insert into s{m}(rowid,b) values(?,?)',source())
        db.commit()
        stats[m]=dict(ready_s=time.perf_counter()-start,readable=len(available),queries={})
        assert db.execute(f'select count(*) from s{m}').fetchone()[0]==len(available)
        for word in WORDS:
            result=get(m,word);saved[m,word]=key(result)
            ref=sorted([(p,hits[word][r]) for p,(r,_) in available.items() if r in hits[word]],key=lambda x:(-x[1],x[0]))
            assert ref==result
            older=dict(get(m-30,word)) if m not in STARTS else {}
            stats[m]['queries'][word]=dict(hits=len(result),top10=ref[:10],unedited=sum(available[p][1]==0 for p,_ in ref),
                                           enter=len(dict(result).keys()-older.keys()) if older else None,leave=len(older.keys()-dict(result).keys()) if older else None)
        print(m,len(available),flush=True)
    for (m,w),h in saved.items():assert key(get(m,w))==h
    db.close()
    write(dst/'search.json',dict(index_bytes=(dst/'fts.db').stat().st_size,cutoffs=stats,stable=len(saved)))
if __name__=='__main__':run(P/sys.argv[1])
