"""Re-check every added opening projection with equal-second revisions against its full parent order."""
from body_checkpoint import *
from land import remote
import gzip,itertools,subprocess,hashlib
def run():
    proof=load_json(R/'followchain276.json')['report']
    pins=proof['inputs']
    ties={}
    digests={}
    for num in range(253,277):
        item=verify(num)
        path=home/f'p{num}.tsv.gz'
        digests[str(num)]=sha(path)
        with gzip.open(path,'rt',encoding='ascii') as src:
            for key,group in itertools.groupby(src,lambda s:s.split('\t',1)[0]):
                lines=list(group)
                if len(lines)==1:continue
                pid=int(key)
                assert pid not in ties and item['lo']<=pid<=item['hi']
                ties[pid]=[r.strip().split('\t')[1:] for r in lines]
    code="""import sys,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import digest
import duckdb
pins=%r
for p,k in [('population/xml276_months18.parquet','current'),('population/xml252_months18.parquet','before'),
 ('childguard252/combined.parquet','prior'),('chainaudit252/chains.parquet','chain')]:
    assert digest(Path(p))==pins[k]
c=duckdb.connect(config={'threads':2,'memory_limit':'3GB'})
for m in ['2024-12','2025-01']:
    f='partitions/events/'+m+'.parquet'
    p,=Path('.').glob('UPLOAD_SHA256_*_events_'+m+'.txt')
    assert digest(Path(f))+'  '+Path.cwd().name+'/'+f in p.read_text().splitlines()
def query(s):return c.execute(s).fetchall()
c.execute(\"\"\"create temp table added as select x.page_id,x.ties,x.ts,b.rev as target_rev,b.nbytes size_target,h.tip
 from 'population/xml276_months18.parquet' x anti join 'population/xml252_months18.parquet' y using(page_id)
 left join 'childguard252/combined.parquet' b using(page_id) left join 'chainaudit252/chains.parquet' h using(page_id) where x.ties>1\"\"\")
a=query('select page_id,ties,target_rev,size_target,tip from added')
events=query(\"\"\"select e.page_id,e.rev,e.parent,e.nbytes,e.content_hash,strftime(e.ts,'%%Y-%%m-%%d %%H:%%M:%%S'),e.entity,e.action
 from read_parquet(['partitions/events/2024-12.parquet','partitions/events/2025-01.parquet']) e join added using(page_id,ts)\"\"\")
print(json.dumps([a,events]))"""%pins
    table,events=json.loads(remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
        input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert {p:n for p,n,*_ in table}=={p:len(x) for p,x in ties.items()}
    details=[]
    for pid,count,target,length,tip in sorted(table):
        if target is None and tip is None:continue
        batch=ties[pid]
        assert len({x[1] for x in batch})==1 and batch[0][1]<'2025-02-01'
        ids={int(x[0]) for x in batch}
        succ={int(x[2]):int(x[0]) for x in batch}
        roots={int(x[0]) for x in batch if int(x[2]) not in ids}
        path=[]
        if len(roots)==1 and len(ids)==len(succ)==count:
            cur=next(iter(roots))
            while cur is not None and cur not in path:
                path.append(cur)
                cur=succ.get(cur)
            if cur is not None or len(path)!=count:path=[]
        sig={(int(v),int(par),int(nb) if nb else None,h or None,ts) for v,ts,par,nb,qual,h,k in batch}
        verified={(v,par or 0,nb,h,ts) for p,v,par,nb,h,ts,ent,act in events if p==pid and ent=='revision'}
        moves=[act for p,v,par,nb,h,ts,ent,act in events if p==pid and ent=='page']
        details.append(dict(page_id=pid,cohort='candidate' if target else 'chain',revisions=count,
            ordered=path,target=target or tip,terminal_matches=bool(path and path[-1]==(target or tip)),
            event_signatures=sig==verified,content_ok=all(r[4]=='ok' and r[5] for r in batch),
            operations=moves))
    assert sum(r['cohort']=='candidate' for r in details)==proof['screen']['same_second']
    result=dict(input_hashes=digests,full_groups=len(ties),cases=details,used_for_selection=False,sample_drawn=False)
    p=R/'tie_increment276.json'
    if not p.exists():js(p,result)
    assert load_json(p)==result
    print(len(ties),len(details),sum(x['terminal_matches'] for x in details))
if __name__=='__main__':run()
