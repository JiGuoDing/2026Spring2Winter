"""Read the unmodified, already guarded frame and its corroborating events from gpu04."""
import subprocess,json,gzip
from land import ROOT,remote
from base import P,R,D,sha
from tail_stage import save
from jan_ranges import encoded,read

OUT=P/'tail3108/candidate_inputs29.json.gz'
SUMMARY=R/'candidate_inputs29.json'
def pins():
    assert sha(R/'refresh3108.json')=='ed1935cb8a4396c1083781eb4486450c9ed4ac792ebc7e015ac746f452e577e1'
    assert sha(R/'review_status3108.json')=='2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973'
    inputs=read(R/'refresh3108.json')['report']['inputs']
    return {'childguard3108/combined.parquet':read(R/'review_status3108.json')['combined_sha256'],
        'population/jan22_31.parquet':inputs['events'],'guard108/decisions.parquet':inputs['guard'],
        'heldIdentity72/held.parquet':inputs['held'],
        'dispute_inputs/actions.parquet':read(R/'heldIdentity72.json')['report']['inputs']['actions']}

QUERY="""
import sys,socket,gzip,json
from pathlib import Path
sys.path[:0]=['runtime/python313','control']
from node_audit import ROOT,digest
import duckdb
assert Path.cwd()==ROOT and socket.gethostname().split('.')[0]=='gpu04'
for f,h in pins.items():
    assert (ROOT/f).resolve()==ROOT/f and digest(Path(f))==h, f
c=duckdb.connect(config={'threads':2,'memory_limit':'5GB','temp_directory':''})
c.execute('''create temp table pending as
    select page_id,title,rev,nbytes,cohort,route,finding,heat_band,recency,size_bin,
           visits,same_title,evidence
    from 'childguard3108/combined.parquet' where body='not_covered' ''')
assert c.execute('select count(*),count(distinct page_id),count(distinct rev) from pending').fetchone()==(195312,)*3
result=c.execute('''select p.*, e.ts as event_ts, coalesce(e.parent,0) event_parent, e.nbytes event_bytes,
   e.content_hash as event_hash,
   case when p.cohort='guard' then g.ts when p.cohort='reviewed' then h.proposed_ts
        when p.cohort='restored' then a.ts end as review_ts,
   case when p.cohort='guard' then coalesce(g.parent,0) when p.cohort='reviewed' then h.proposed_parent
        when p.cohort='restored' then coalesce(a.parent,0) end as review_parent,
   case when p.cohort='guard' then g.content_hash when p.cohort='reviewed' then h.proposed_hash
        when p.cohort='restored' then a.content_hash end as review_hash,
   case when p.cohort='guard' then g.rev else p.rev end as review_rev
 from pending p
 left join 'population/jan22_31.parquet' e on e.page_id=p.page_id and e.rev=p.rev and e.entity='revision'
 left join 'guard108/decisions.parquet' g on g.page_id=p.page_id
 left join 'heldIdentity72/held.parquet' h on h.page_id=p.page_id
 left join 'dispute_inputs/actions.parquet' a on a.page_id=p.page_id and a.rev=p.rev and a.entity='revision'
 order by p.page_id''')
cols=[r[0] for r in result.description]
data=result.fetchall()
assert len(data)==len({r[0] for r in data})==195312
sys.stdout.buffer.write(gzip.compress(json.dumps(dict(columns=cols,rows=data,pins=pins),default=str,
           ensure_ascii=False,separators=(',',':')).encode(),compresslevel=3,mtime=0))
"""

def capture():
    p=pins()
    if not OUT.exists():
        code='pins='+repr(p)+'\n'+QUERY
        response=remote('gpu04',f'cd {ROOT} && nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -',
            input=code.encode(),stdout=subprocess.PIPE,timeout=600)
        d=json.loads(gzip.decompress(response.stdout))
        assert d['pins']==p and len(d['rows'])==195312
        save(OUT,response.stdout)
    data=json.loads(gzip.decompress(OUT.read_bytes()))
    assert data['pins']==p and len(data['rows'])==195312
    from tail_review import targets
    expected,_=targets()
    assert {r[0]:r[2] for r in data['rows']}==expected
    info=dict(count=len(expected),pins=p,columns=data['columns'],data_sha256=sha(OUT),script=sha(D/'tail_candidate_inputs29.py'))
    save(SUMMARY,encoded(info))
    print(info['count'],info['data_sha256'])

if __name__=='__main__':capture()
