"""Read-only remote union check. Do not materialize a roster or sample."""
from base import D,R,P,sha
from jan_ranges import read,save,encoded
from archive_frame29 import bundle
from tail_frame_store29 import execute
from sampling_ready29 import key_from_columns
from sample_design import quotas
from frame_proposal29 import verify_storage,DIR,HOME
import sys

QUERY=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
for p,h in args['files'].items():assert digest(root/p)==h,p
con=duckdb.connect(config={'threads':2,'memory_limit':'6GB','temp_directory':''})
q=con.execute
def val(sql):return q(sql).fetchone()[0]
q("create temp view b as from 'childguard3108/combined.parquet'")
def load(name,source):
    q("create temp table "+name+" as from read_json_auto(?,format='newline_delimited',sample_size=-1)",[source])
load('a','admit_open29/admit_open29_additions.jsonl.gz')
load('r','opening_roles29/opening_roles29.jsonl.gz')
load('l',args['ledger'])
load('m',args['decisions'])
q('''create temp table redirect_ids as
 select page_id,rev from r where role='redirect_evidence'
 union all select previous.page_id,previous.rev from l where role='redirect_evidence'
 union all select page_id,rev from m where proposal='redirect_version' and strict!='exact_redirect' ''')
n=val("select count(*) from redirect_ids")
assert n==val("select count(distinct page_id) from redirect_ids")==val("select count(*) from b join redirect_ids using(page_id,rev)")
pairs={}
for k in ['page_id','rev','title']:
    pair=q("select count("+k+"),count(distinct "+k+") from a").fetchone()
    assert pair==(1625,1625)
    pairs[k]=val("select count(*) from b join a using("+k+")")
    assert pairs[k]==0,(k,pairs[k])
base=q("select count(*),count(distinct page_id),count(distinct rev),count(distinct title) from b").fetchone()
assert base[0]==base[1]==6945523
remain=q('''select recency,size_bin,heat_band,count(*) from b anti join redirect_ids using(page_id,rev)
 group by 1,2,3 order by 1,2,3''').fetchall()
plus=q('select cell,count(*) from a group by 1 order by 1').fetchall()
print(json.dumps(dict(original=base,redirects=n,collisions=pairs,remain=remain,added=plus)))
"""
def validate(result,doc,checkpoint):
    assert result['original'][:2]==[6945523,6945523]
    assert result['collisions']==dict(page_id=0,rev=0,title=0)
    frame={key_from_columns(a,b,c):n for a,b,c,n in result['remain']}
    addition={tuple(cell):n for cell,n in result['added']}
    assert len(frame)==len(result['remain'])==75 and addition.keys()<=frame.keys()
    assert sum(addition.values())==doc['additions']==1625
    t=doc['trial'];cells={tuple(x['cell']):x for x in t['rows']}
    assert len(t['rows'])==75 and frame.keys()==cells.keys()
    assert result['redirects']==checkpoint['roles']['redirect_evidence']+sum(x['new_redirects'] for x in t['rows'])
    joint={k:v+addition.get(k,0) for k,v in frame.items()}
    assert all(cells[k]['added']==addition.get(k,0) and cells[k]['proposed']==v for k,v in joint.items())
    assert sum(joint.values())==t['conditional_population']==6945523-result['redirects']+1625
    assert quotas(joint,1000000)=={k:v['trial_quota'] for k,v in cells.items()}
def run(n,write):
    assert __debug__ and n in (60,80,92)
    strict='opening_late29_%03d'%n;proposal='frame_proposal29_%03d'%n
    pins={};remote={'childguard3108/combined.parquet':'daa7861586e17b46a90f50c6f0235fba9074c160fb683d0325dbb5d31dcf48fe'}
    for k,p in [('opening_roles29',HOME/'opening_roles29.jsonl.gz'),('admit_open29',HOME/'admit_open29_additions.jsonl.gz'),
                (strict,DIR/(strict+'.jsonl.gz')),(proposal,DIR/(proposal+'.jsonl.gz'))]:
        f=R/(k+'.json');pins[k]=verify_storage(k,[f,p])
        remote[k+'/'+p.name]=sha(p)
    cfg=dict(files=remote,ledger=strict+'/'+strict+'.jsonl.gz',decisions=proposal+'/'+proposal+'.jsonl.gz')
    doc=read(R/(proposal+'.json'));before=read(R/(strict+'.json'))
    assert doc['checkpoint_storage']==pins[strict] and doc['static_storage']==pins['admit_open29']
    result=execute('gpu04',QUERY,cfg)
    validate(result,doc,before)
    tag='check_union29_%03d'%n;out=R/(tag+'.json')
    d=dict(number=n,storage=pins,sources=remote,result=result,quota_cells=75,quota_total=1000000,
           script=sha(D/'check_union29.py'),proposed=doc['trial']['conditional_population'],
           draw_allowed=False,integrated=False,membership_changed=False)
    if write:save(out,encoded(d))
    assert read(out)==d
    paths=[out,D/'check_union29.py',D/'test_check_union29.py']
    print(result['original'],result['collisions'],d['proposed'],bundle(tag,{p.name:p for p in paths},write,R/(tag+'_storage.json')))
if __name__=='__main__':run(int(sys.argv[1]),sys.argv[2:]==['--publish'])
