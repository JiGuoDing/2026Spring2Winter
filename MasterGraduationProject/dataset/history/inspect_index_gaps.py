"""Read-only cross-host check. Only aggregated counts and digests remain on this machine."""
from land import *
from concurrent.futures import ThreadPoolExecutor
import time

def fingerprint(v):
    return hashlib.sha256(json.dumps(v,separators=(',',':'),sort_keys=True).encode()).hexdigest()

def lookup(host,code):
    for attempt in range(4):
        try:
            result=remote(host,f"cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -",
                input=code.encode(),stdout=subprocess.PIPE)
            return json.loads(result.stdout)
        except subprocess.CalledProcessError as ex:
            if ex.returncode!=255 or attempt==3:raise
            time.sleep(20)

def inspect(n):
    assert n in range(588,757,24)
    def read(tag):return json.loads((R/(tag+'.json')).read_bytes())
    ref=read('routegaps'+str(n))['report']
    routes=read(f'catalog_xml{n}_months18')['routes']
    intervals=[]
    for x in routes:
        if x['storage']!='sqlite+zstd':continue
        name=x['directory'].split('/')[-1]
        assert x['directory']==ROOT+'/shards/'+name and name[0]=='p' and name[1:].isdigit()
        intervals.append([x['lo'],x['hi'],x['host'],name,x['manifests'][-1]])
    intervals.sort()
    assert len(intervals)==n and all(a[1]<b[0] for a,b in zip(intervals,intervals[1:]))
    src="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest,ROOT
import duckdb
n,ranges,hashes=%r
c=duckdb.connect(config={'threads':2,'memory_limit':'4GB'})
for table,name,h in [('pending',f'childguard{n}/combined',hashes[0]),('fixed',f'routegaps{n}/fixed',hashes[1]),
 ('history','queuehistory564/selected',hashes[2]),('xml',f'population/xml{n}_months18',hashes[3])]:
    src=Path(name+'.parquet')
    assert digest(src)==h
    c.execute(f"create view {table} as from '{src}'")
c.execute("create temp table inventory(lo bigint,hi bigint,job varchar)")
c.executemany("insert into inventory values (?,?,?)",[(lo,hi,job) for lo,hi,_,job,_ in ranges])
c.execute('''create temp table need as
 select page_id,'pending' role_name from pending where body='not_covered'
 union all select page_id,'fixed' from fixed where not has_tip and status='integrated';
 create temp table routed as select page_id,role_name,job from (
 select t.*,r.job,r.hi from need t asof left join inventory r on t.page_id>=r.lo)
 where page_id<=hi''')
assert c.execute('select count(*) from routed join xml using(page_id)').fetchone()==(0,)
stats=c.execute('''with act as (select page_id,count(*) events,countif(entity='page' and action='create') births,
 countif(entity='revision') edits from history group by page_id)
 select count(*),countif(events=1 and births=1),countif(edits>0),countif(events is null)
 from routed left join act using(page_id) where role_name='fixed' ''').fetchone()
print(json.dumps([stats,c.execute('select job,page_id,role_name from routed order by job,page_id').fetchall()]))
"""%((n,intervals,[ref['inputs']['provisional'],ref['sha256'],read('queuehistory564')['report']['tables']['selected']['sha256'],ref['inputs']['current']]),)
    history,raw=lookup('gpu04',src)
    # A page split across revision pieces can also lie inside an ordinary
    # page interval. One ordinary shard cannot certify its entire history.
    split=set(ref['inputs']['pieces'])
    rows=[row for row in raw if row[1] not in split]
    excluded=[row for row in raw if row[1] in split]
    assert all(role=='pending' for _,_,role in excluded)
    expect={g[0]:g[3] for g in ref['groups'] if g[2]=='integrated' and not g[1]}
    expected={'pending':expect['pending'],'fixed':expect['unresolved']}
    assert sum(expected.values())==len(rows)==len(set(i for _,i,_ in rows)),(expected,len(rows),history)
    tasks={'gpu04':{},'gpu05':{}}
    catalog={j:(h,m,lo,hi) for lo,hi,h,j,m in intervals}
    for job,i,category in rows:
        host,manifest,lo,hi=catalog[job]
        assert lo<=i<=hi
        tasks[host].setdefault(job,[manifest,[]])[1].append((i,category))
    def query(host):
        code="""import sys,json,sqlite3,socket,hashlib
from pathlib import Path
from collections import Counter
sys.path.insert(0,'control')
from node_audit import digest,ROOT,BASE
host,tasks=%r
assert host==socket.gethostname().split('.')[0] and Path.cwd()==ROOT
counts=Counter()
present=Counter()
proof=[]
for name,(manifest,ids) in sorted(tasks.items()):
    path=ROOT/'shards'/name/'index.sqlite'
    assert path.resolve()==path and (BASE/manifest).parent==ROOT
    expected={rel:h for h,rel in (line.split('  ',1) for line in (BASE/manifest).read_text().splitlines())}
    h=expected[str(path.relative_to(BASE))]
    assert digest(path)==h
    proof.append((name,h))
    c=sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)
    try:
        for pid,role in ids:
            counts[role]+=1
            if c.execute("select 1 from revision where page=? and ts<'2025-02-01' limit 1",(pid,)).fetchone():
                present[role]+=1
    finally:c.close()
print(json.dumps(dict(shards=len(proof),checked=counts,found=present,index_hashes=hashlib.sha256(json.dumps(proof).encode()).hexdigest())))
"""%((host,tasks[host]),)
        return lookup(host,code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        data=dict(zip(tasks,pool.map(query,tasks)))
    for role,v in expected.items():assert sum(x['checked'].get(role,0) for x in data.values())==v
    obj=dict(checkpoint=n,hosts=data,history_fixed=history,expected=expected,split_overlap=excluded,probes_sha256=fingerprint(rows),
        intervals_sha256=fingerprint(intervals),script=sha(Path(__file__)),routegaps=ref['sha256'],draw_allowed=False)
    dest=R/f'index_gaps{n}.json'
    if not dest.exists():js(dest,obj)
    assert json.loads(dest.read_bytes())==obj
    print(now(),expected,history,{k:v['found'] for k,v in data.items()},flush=True)
if __name__=='__main__':inspect(int(sys.argv[1]))
