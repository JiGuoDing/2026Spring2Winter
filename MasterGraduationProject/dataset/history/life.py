"""Event-time interpretation. State at a request uses the last *strictly earlier* second."""
from dataclasses import dataclass
from itertools import groupby
from collections import Counter
from identity_input import *
@dataclass(frozen=True,slots=True)
class State:
    status:str
    ns:int=None
    title:str=None
    rev:int=None
    generation:int=0
    source_kind:str=None
    target:str=None
    fragment:str=None
    reason:str=''

def advance(prev,events):
    # Event tuple: entity,action,ns,title,rev,source_kind,target,fragment,parent.
    edits=[e for e in events if e[0]=='revision']
    acts=Counter(e[1] for e in events if e[0]=='page')
    names={(e[2],e[3]) for e in events}
    ns,title=next(iter(names)) if len(names)==1 else (None,None)
    gen=prev.generation if prev else 0
    def stop(reason,status='unknown'):
        return State(status,ns,title,generation=gen,reason=reason)
    if acts['delete']==len(events):return stop('delete','deleted')
    if acts['delete'] or len(edits)>1 or acts['move']>1 or acts['restore']>1:return stop('same_second')
    if acts['merge']:return stop('merge')
    if any(k not in ('create','create-page','move','restore') for k in acts):return stop('unhandled')
    if ns is None or not title:return stop('name_conflict')
    born=acts['create'] or acts['create-page']
    if acts['restore']:
        if acts['move'] or born or edits:return stop('same_second')
        gen+=1
        return stop('restore','pending')
    if prev and prev.status=='deleted' and not born:return stop('missing_restore')
    if prev and prev.status=='unknown' and not born:return stop('unresolved_history')
    if born:
        gen+=1
        if acts['move'] or (prev and prev.status not in ('deleted','pending')):return stop('ambiguous_birth')
    if not gen:gen=1
    if prev and prev.status in ('live','pending') and not born and (prev.ns,prev.title)!=(ns,title) and not acts['move']:
        return stop('unlogged_rename')
    if edits:
        _,_,_,_,rev,kind,target,fragment,parent=edits[0]
        if not rev:return stop('no_revision')
        if prev and prev.status=='live' and not born and parent!=prev.rev:
            return stop('parent_gap')
        return State('live',ns,title,rev,gen,kind or 'unverified',target if kind else None,fragment if kind else None,
                     'move_edit' if acts['move'] else 'edit')
    if acts['move'] and prev and prev.status=='live' and (prev.ns,prev.title)!=(ns,title):
        return State('live',ns,title,prev.rev,gen,prev.source_kind,prev.target,prev.fragment,'move')
    return stop('no_confirmed_revision','pending')
def chunks(cur):
    while batch:=cur.fetchmany(12000):yield from batch
def build():
    ensure_space(150)
    dst=H/'states.parquet'
    if dst.exists():raise FileExistsError(dst)
    paths=[]
    for month in months:
        p=H/(month+'.parquet')
        rec=json.loads(p.with_suffix('.json').read_bytes())
        assert rec['source']==fingerprint(month) and sha(p)==rec['sha256']
        paths.append(p.as_posix())
    src=P/'text/redirects.tsv.gz'
    meta=json.loads((P/'text/redirects.json').read_bytes())
    assert meta['sha256']==sha(src) and meta['parser']==sha(D/'redirect_source.py')
    c=db(threads=1,limit='370MB')
    c.execute(f"""create view e as select * from read_parquet({paths!r});
        create temp table body(archive int,rev bigint,page_id bigint,ts timestamp,parent bigint,
        nbytes bigint,quality varchar,digest varchar,kind varchar,target varchar,fragment varchar);
        copy body from '{src.as_posix()}' (format csv,header false,compression gzip,delim '\t',quote '',escape '')""")
    assert c.execute("select count(*),count(distinct rev) from body").fetchone()==(meta['records'],)*2
    # Include unmatched XML as unresolved evidence. Do not use an older body when a later revision is missing.
    c.execute("""create temp table joined as
      select e.page_id,e.ts,e.entity,e.action,e.ns,e.title,e.rev,
       case when b.rev is not null and b.quality in ('ok','empty') and e.nbytes=b.nbytes and
           coalesce(e.parent,0)=b.parent and e.content_hash=b.digest then b.kind end as kind,
       b.target,b.fragment,e.parent from e left join body b using(page_id,rev,ts)""")
    c.execute("""create temp table missing as select b.* from body b anti join e using(page_id,rev,ts)
             where b.ts>='2024-05-01'""")
    stats=dict(body_rows=meta['records'],source_status=dict(c.execute("select kind,count(*) from body group by 1").fetchall()),
               events=c.execute("select count(*) from e").fetchone()[0],
               xml_without_event=c.execute('select count(*) from missing').fetchone()[0],
               confirmed=dict(c.execute("select kind,count(*) from joined where kind is not null group by 1").fetchall()))
    print(now(),stats,flush=True)
    assert c.execute("select count(*) from joined").fetchone()[0]==stats['events']
    assert c.execute("select count(*) from joined where kind is not null and ts>='2024-12-01'").fetchone()[0]==28485
    csvpath=H/f'state_{os.getpid()}.csv'
    cur=c.execute("""select * from (select * from joined union all
        select page_id,ts,'unknown','no_event',null,null,rev,null,null,null,parent from missing)
        order by page_id,ts""")
    totals=Counter();pages=0
    with csvpath.open('x',newline='',encoding='utf8') as f:
        writer=csv.writer(f,lineterminator='\n')
        for pid,sequence in groupby(chunks(cur),lambda x:x[0]):
            prev=None
            pages+=1
            for t,rows_in in groupby(sequence,lambda x:x[1]):
                events=[x[2:] for x in rows_in]
                state=advance(prev,events)
                writer.writerow([pid,t,state.status,state.ns,state.title,state.rev,state.generation,
                                 state.source_kind,state.target,state.fragment,state.reason,len(events)])
                totals[state.reason]+=1
                prev=state
    tmp=dst.with_suffix(f'.{os.getpid()}.part')
    c.execute(f"""copy (select * from read_csv('{csvpath.as_posix()}',header=false,auto_detect=false,
       columns={{'page_id':'bigint','ts':'timestamp','status':'varchar','ns':'integer','title':'varchar','rev':'bigint',
       'generation':'int','kind':'varchar','target':'varchar','fragment':'varchar','reason':'varchar','n':'int'}}))
       to '{tmp.as_posix()}' (format parquet,compression zstd,row_group_size 32768)""")
    n,events=c.execute(f"select count(*),sum(n) from read_parquet('{tmp.as_posix()}')").fetchone()
    assert n==sum(totals.values()) and events==stats['events']+stats['xml_without_event']
    c.close()
    tmp.rename(dst)
    stats.update(pages=pages,seconds=n,dispositions=totals,sha256=sha(dst),algorithm=sha(Path(__file__)))
    js(R/'identity_build.json',stats)
    print(now(),stats,flush=True)
    csvpath.unlink()
if __name__=='__main__':build()
