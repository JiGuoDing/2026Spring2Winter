"""For each window edit retrieve both exact historical versions, retaining unavailable parents."""
from collections import defaultdict,Counter
import sqlite3,datetime
assert digest(Path('control/pack_history.py'))==arg['codec']
from pack_history import codec
for key,h in arg['shard'].items():assert digest(ROOT.parent/key)==h
assert digest(Path('bizmore420/edit_size.parquet'))==arg['size']
events=rows("from 'bizmore420/edit_size.parquet' order by page_id,ts,rev")
wanted={v for i,r,t,p,b in events for v in (r,p) if v}
db=sqlite3.connect('file:shards/p325/index.sqlite?mode=ro&immutable=1',uri=True)
blocks=defaultdict(list)
info={}
for v in sorted(wanted):
    row=db.execute('select page,ts,parent,bytes,status,digest,block,offset from revision where rev=?',(v,)).fetchone()
    if row is None:continue
    i,t,parent,b,status,h,block,pos=row
    info[v]=(i,t,parent,b,status)
    if status in ('ok','empty') and t<'2025-02-01':
        blocks[block].append((v,b,h,pos))
parsed={}
with open('shards/p325/body.zst','rb') as body:
    for block,group in sorted(blocks.items()):
        a,length,n,h=db.execute('select addr,compressed,raw,sha256 from block where id=?',(block,)).fetchone()
        body.seek(a)
        raw=codec(body.read(length),n)
        assert hashlib.sha256(raw).hexdigest()==h
        for v,b,s,pos in group:
            part=raw[pos:pos+b]
            assert len(part)==b and int(hashlib.sha1(part).hexdigest(),16)==int(s,36)
            txt=part.decode('utf8')
            tokens=scan(txt)
            count=None if tokens is None else sum(k=='ref' for k,*_ in tokens)
            parsed[v]=(b,count if count==refs(txt)==recount(txt) else None)
db.close()
pairs=[]
for i,r,t,p,b in events:
    if r not in info:state='missing_child'
    elif info[r][:4]!=(i,str(t),p,b):state='child_mismatch'
    elif not p:state='no_parent'
    elif p not in info:state='missing_parent'
    elif info[p][0]!=i:state='other_page'
    elif info[p][1]>=str(t):state='time_unconfirmed'
    elif p not in parsed or r not in parsed:state='unreadable'
    else:state='paired'
    old,oldmarks=parsed[p] if state=='paired' else (None,None)
    new,newmarks=parsed[r] if state=='paired' else (None,None)
    pairs.append((i,r,t,p,state,old,new,oldmarks,newmarks))
c.execute("""create temp table pairs(page_id bigint,rev bigint,ts timestamp,parent bigint,status varchar,
 parent_bytes bigint,child_bytes bigint,parent_refs int,child_refs int)""")
c.executemany('insert into pairs values (?,?,?,?,?,?,?,?,?)',pairs)
reports=[]
for a in arg['cases']:
    window=[x for x in pairs if a['start']<=str(x[2])<a['stop']]
    grouped=defaultdict(list)
    for row in window:grouped[row[0]].append(row)
    obj=dict(start=a['start'],stop=a['stop'],edits=len(window),coverage=dict(Counter(x[4] for x in window)))
    for key,sql in queries.items():
        size=key=='revision_changes'
        idx=5 if size else 7
        expected=[];all_diffs=[]
        for i,items in sorted(grouped.items()):
            diffs=[v[idx+1]-v[idx] for v in items if v[idx] is not None and v[idx+1] is not None]
            all_diffs.extend(diffs)
            missing=len(items)-len(diffs)
            tail=(missing,sum(d for d in diffs if d>0) if diffs else None) if size else (
                sum(d>0 for d in diffs),sum(d<0 for d in diffs),diffs.count(0),missing)
            expected.append((i,len(items),len(diffs),*tail,sum(diffs) if diffs else None))
        actual=c.execute(sql,dict(start=a['start'],stop=a['stop'])).fetchall()
        assert actual==expected,(key,len(actual),len(expected))
        obj[key]=dict(pages=len(actual),paired=len(all_diffs),up=sum(d>0 for d in all_diffs),
            down=sum(d<0 for d in all_diffs),equal=all_diffs.count(0),net=sum(all_diffs) if all_diffs else None,
            result_sha256=hashlib.sha256(json.dumps(actual,separators=(',',':')).encode()).hexdigest())
    reports.append(obj)
out.mkdir()
target=out/'pairs.parquet'
c.execute(f"copy (from pairs order by page_id,ts,rev) to '{target}' (format parquet,compression zstd)")
publish(dict(cases=reports,sha256=digest(target),query_hashes={k:hashlib.sha256(s.encode()).hexdigest() for k,s in queries.items()},
    draw_allowed=False,production=False),'逐条回读历史父子正文，核对净字节与显式引注标记变化，未补写缺失版本',[target])
