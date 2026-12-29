"""Reconstruct as-of page facts without carrying a superseded fact through missing data."""
import sqlite3
from collections import Counter,defaultdict
from datetime import datetime
assert digest(Path('control/pack_history.py'))==arg['codec']
from pack_history import codec
for key,h in arg['shard'].items():assert digest(ROOT.parent/key)==h
for name in ('pages','tokens','sources'):
    p=Path(f'bizsource420/{name}.parquet')
    assert digest(p)==arg['facts'][name]['sha256']
    c.execute(f"create view {name} as from '{p}'")
for key,p in [('frame','childguard540/combined.parquet'),('feb','partitions/events/2025-02.parquet')]:
    assert digest(Path(p))==arg[key]
assert one("""with current_frame as (select * from 'childguard540/combined.parquet' where page_id between 57290653 and 57354113)
 select count(*) from pages p full join current_frame f using(page_id)
 where (p.title,p.rev,p.nbytes,p.body) is distinct from (f.title,f.rev,f.nbytes,f.body)""")== (0,)
ev=rows("""select v.page_id,v.ts,v.rev,v.parent,v.nbytes,v.content_hash,v.ns,v.title=p.title,v.entity
 from 'partitions/events/2025-02.parquet' v join pages p using(page_id) order by v.ts,v.rev""")
assert ev and len({x[2] for x in ev})==len({x[:2] for x in ev})==len(ev)
assert all(x[-3:]==(0,True,'revision') and datetime(2025,2,1)<=x[1]<datetime(2025,3,1) for x in ev)
initial={i:(r,b,status,h,ref) for i,r,b,status,h,ref in rows("""select page_id,rev,nbytes,body,source_digest,ref_count
 from pages left join sources using(page_id,rev)""")}
targets={e[0] for e in ev}
base=defaultdict(set)
for i,k,t in rows("select page_id,kind,target from tokens where kind in ('category','link')"):
    if i in targets:base[i,k].add(t)
def sig(values):
    return hashlib.sha256(json.dumps(sorted(set(values)),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
db=sqlite3.connect('file:shards/p325/index.sqlite?mode=ro&immutable=1',uri=True)
blocks=defaultdict(list)
facts={}
prev={i:v[0] for i,v in initial.items()}
for i,t,r,parent,b,h,*_ in ev:
    assert prev[i]==parent
    prev[i]=r
    hit=db.execute("select page,ts,parent,bytes,digest,status,kind,block,offset from revision where rev=?",(r,)).fetchone()
    if not hit:state='not_in_shard'
    elif hit[5]!='ok':state='xml_'+hit[5]
    elif not h or hit[:5]!=(i,str(t),parent,b,h):state='metadata_unverified'
    elif hit[6]!='no_directive':state='redirect_or_uncertain'
    else:
        blocks[hit[7]].append((r,b,h,hit[8]))
        continue
    facts[r]=(state,None,None,None,None,None)
with open('shards/p325/body.zst','rb') as body:
    for block,entries in sorted(blocks.items()):
        a,n,length,d=db.execute('select addr,compressed,raw,sha256 from block where id=?',(block,)).fetchone()
        body.seek(a)
        raw=codec(body.read(n),length)
        assert hashlib.sha256(raw).hexdigest()==d
        for r,b,h,off in entries:
            data=raw[off:off+b]
            assert len(data)==b and int(hashlib.sha1(data).hexdigest(),16)==int(h,36)
            txt=data.decode()
            marks=scan(txt)
            num=None if marks is None else sum(k=='ref' for k,*_ in marks)
            if num is None or not num==refs(txt)==recount(txt):
                facts[r]=('parse_unknown',None,None,None,None,None)
            else:
                facts[r]=('known',h,b,num,*[sig(t for k,t,*_ in marks if k==kind) for kind in ('category','link')])
db.close()
assert len(facts)==len(ev)
prior={}
for i in targets:
    r,b,state,h,num=initial[i]
    prior[i]=('known',h,b,num,sig(base[i,'category']),sig(base[i,'link'])) if state=='text_checked' and num is not None else ('opening_unknown',None,None,None,None,None)
ledger=[]
masks=Counter()
for i,t,r,parent,*_ in ev:
    old=prior[i]
    new=facts[r]
    if old[0]==new[0]=='known':
        flags=[old[j]!=new[j] for j in (1,2,3,4,5)]+[(old[3]==0)!=(new[3]==0)]
        assert flags[0] or not any(flags[1:])
        masks[''.join(str(int(x)) for x in flags)]+=1
    else:flags=[None]*6
    ledger.append((i,t,r,parent,old[0],*new,*flags))
    prior[i]=new
c.execute("""create temp table ledger(page_id bigint,ts timestamp,rev bigint,parent bigint,previous_state varchar,
 state varchar,source_digest varchar,nbytes bigint,ref_count int,category_digest varchar,link_digest varchar,
 body_changed boolean,bytes_changed boolean,ref_changed boolean,category_changed boolean,link_changed boolean,zero_changed boolean)""")
c.executemany("insert into ledger values ("+','.join('?'*17)+")",ledger)
obj=dict(events=len(ev),pages=len(targets),states=counts('select state,count(*) from ledger group by state'),
 pairs=rows('select previous_state,state,count(*) from ledger group by all order by all'),
 comparable=sum(masks.values()),masks=dict(masks),changed={key:one(f'select countif({key}_changed) from ledger')[0]
 for key in ('body','bytes','ref','category','link','zero')},draw_allowed=False,production=False)
out.mkdir()
dest=out/'versions.parquet'
c.execute(f"copy (from ledger order by ts,rev) to '{dest}' (format parquet,compression zstd)")
obj['sha256']=digest(dest)
publish(obj,'二月固定页段历史变更与语义字段核验。未核实更新显式中止沿用旧值',[dest])
