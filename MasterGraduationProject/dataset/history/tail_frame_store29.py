"""Add the evidence overlay to separate directories and join read-only with the original frame."""
import json,subprocess,sys,hashlib,time
from base import P,D,R,sha
from jan_ranges import read,encoded,save,now,PLAN,PILOT
from candidate_merge29 import FRAME,REPORT,BOUND
from tail_candidate_inputs29 import OUT
from jan_reconcile29 import RESULT,REFERENCE,FINAL
from jan_download29 import FROZEN,lock
from jan_publish29 import ACKS
from land import ROOT,send,remote

TAG='tail_frame29'
JAN='jan_joint29'
HOSTS=('gpu04','gpu05')

def execute(host,src,params):
    code="""import sys,os,socket,json,shutil,hashlib
from pathlib import Path
root=Path(%r)
assert root==root.resolve()==Path.cwd() and socket.gethostname().split('.')[0]==%r
assert root.stat().st_uid==os.getuid()
def digest(p):
    assert p==p.resolve() and root in p.parents
    h=hashlib.sha256()
    with p.open('rb') as f:
        for buf in iter(lambda:f.read(1<<20),b''):h.update(buf)
    return h.hexdigest()
""" % (ROOT,host)
    code+='args='+repr(params)+'\n'+src
    prog='/data1/jgd/software/miniconda3/bin/python' if host=='gpu04' else 'python3'
    q=remote(host,f'cd {ROOT} && nice -n 15 {prog} -B -',input=code.encode(),stdout=subprocess.PIPE,timeout=420)
    return json.loads(q.stdout)

def inventory(final):
    assert __debug__ and sha(REPORT)==REFERENCE and sha(FRAME)==read(REPORT)['overlay_sha256']
    assert sha(PLAN)==FROZEN and sha(OUT)==read(R/'candidate_inputs29.json')['data_sha256']
    for k,h in BOUND.items():assert sha(R/(k+'.json'))==h
    if final:
        doc=read(FINAL)
        assert doc['closed'] and doc['validated']==30997 and doc['frame_sha256']==REFERENCE
        assert sha(RESULT)==doc['details_sha256'] and doc['plan']==FROZEN
        assert doc['script']==sha(D/'jan_reconcile29.py')
        signed=[]
        for key,h in sorted(doc['proofs'].items()):
            p=ACKS/(key+'.json')
            assert sha(p)==h and key==read(p)['key']
            signed.append(read(p))
        assert len(signed)==403
        index=RESULT.with_name('jan_joint29_receipts.json')
        save(index,encoded(signed))
        files=[RESULT,FINAL,index]
    else:
        assert sha(D/'candidate_merge29.py')==read(REPORT)['script']
        files=[FRAME,OUT,REPORT,PLAN,PILOT,R/'candidate_inputs29.json',R/'tail_projection29_storage.json']
        files.extend(D/(f+'.py') for f in (
            'candidate_merge29','tail_candidate_inputs29','jan_ranges','jan_plan29','jan_download29',
            'jan_verify29','jan_publish29','jan_reconcile29','test_candidate_merge29','jan_repair_store',
            'jan_repair_verify','tail_frame_store29'))
    assert all(f.is_file() and f.resolve()==f for f in files)
    return files

VERIFY=r"""
folder=root/args['tag']
assert digest(root.parent/args['manifest'])==args['manifest_hash']
assert {p.relative_to(root.parent).as_posix():digest(p) for p in folder.rglob('*') if p.is_file()}==args['hashes']
parts=0
if args['final']:
    for ack in json.loads((folder/'jan_joint29_receipts.json').read_bytes()):
        if ack['host']!=socket.gethostname().split('.')[0]:continue
        assert digest(root.parent/ack['manifest'])==ack['manifest_sha256']
        for key,h in ack['hashes'].items():
            assert digest(root/'jan_repair29'/ack['key']/key)==h
        parts+=1
print(json.dumps({'parts':parts,'files':len(args['hashes'])}))
"""
JOIN=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
assert digest(root/'childguard3108/combined.parquet')==args['base']
assert digest(root/'tail_frame29/tail_frame29.jsonl.gz')==args['overlay']
con=duckdb.connect(config={'threads':2,'memory_limit':'3GB','temp_directory':''})
q=con.execute
q("create temp table x as from read_json_auto('tail_frame29/tail_frame29.jsonl.gz',format='newline_delimited',sample_size=-1)")
q("create temp table p as select page_id,rev,visits,same_title,evidence,heat_band,cohort from 'childguard3108/combined.parquet' where body='not_covered'")
assert q('select count(*),count(distinct page_id),count(distinct rev) from x').fetchone()==(195312,)*3
assert q('select count(*) from p').fetchone()==(195312,)
assert q('''select count(*) from p full join x using(page_id,rev)
    where x.page_id is null or p.page_id is null or p.visits is distinct from x.visits
    or p.same_title is distinct from x.same_title or p.heat_band is distinct from x.heat_band
    or p.evidence is distinct from x.heat_evidence or p.cohort is distinct from x.cohort''').fetchone()==(0,)
if args['final']:
    q("create temp table y as from read_json_auto('jan_joint29/jan_reconcile29.jsonl.gz',format='newline_delimited',sample_size=-1)")
    assert q('select count(*),count(distinct page_id) from y').fetchone()==(30997,30997)
    assert q('''select count(*) from (from x where assessment='pending_january') a full join y using(page_id,rev)
        where y.page_id is null or a.page_id is null or (not y.verified and y.assessment='text_checked')''').fetchone()==(0,)
    q("create temp view checked as select x.* replace(coalesce(y.assessment,x.assessment) as assessment) from x left join y using(page_id,rev)")
else:q('create temp view checked as from x')
counts=dict(q('select assessment,count(*) from checked group by 1').fetchall())
assert counts==args['counts']
print(json.dumps(dict(assessment=counts,conflicts=0,joined=sum(counts.values()),
        checked_same_frame=6750211+counts['text_checked'],fixed_denominator=6945523)))
"""

def archive(final,allow):
    tag=JAN if final else TAG
    files={tag+'/'+p.name:p for p in inventory(final)}
    report=R/(tag+'_storage.json')
    hashes={'phase2_20261225/'+key:sha(p) for key,p in files.items()}
    hosts={}
    for host in HOSTS:
        receipt=P/'logs'/(host+'_'+tag+'.json')
        if not receipt.exists():
            assert allow and not report.exists()
            free=execute(host,"""f=root/args
assert f.resolve()==f and not f.exists() and not list(root.glob('UPLOAD_SHA256_*_'+args+'.txt'))
print(shutil.disk_usage(root).free)""",tag)
            assert free>10**12+sum(p.stat().st_size for p in files.values())
            send(host,tag,files)
        ack=read(receipt)
        assert ack['hashes']==hashes and ack['host']==host
        h=hashlib.sha256(''.join(v+'  '+k+'\n' for k,v in sorted(hashes.items())).encode()).hexdigest()
        check=execute(host,VERIFY,dict(tag=tag,final=final,hashes=hashes,manifest=ack['manifest'],manifest_hash=h))
        if final:assert check['parts']==read(PLAN)['stats']['batches'][host]
        hosts[host]=dict(check=check,manifest_sha256=h,ack=ack)
    counts=read(REPORT)['assessment']
    if final:
        assert counts.pop('pending_january')==30997
        for k,n in read(FINAL)['by_assessment'].items():counts[k]=counts.get(k,0)+n
    joined=execute('gpu04',JOIN,dict(final=final,counts=counts,
        base=read(R/'review_status3108.json')['combined_sha256'],overlay=sha(FRAME)))
    save(report,encoded(dict(receipts=hosts,joined=joined,draw_allowed=False,integrated=False)))
    print(now(),tag,joined,flush=True)

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    if sys.argv[1:]==['--follow']:
        with lock('joint'):
            start=time.monotonic()
            while not FINAL.exists():
                if time.monotonic()-start>86400:raise TimeoutError('January verification not yet closed')
                time.sleep(60)
            archive(True,True)
    elif sys.argv[1:]==['--publish']:archive(False,True)
    elif not sys.argv[1:]:
        archive(False,False)
        if (R/(JAN+'_storage.json')).exists():archive(True,False)
    else:raise ValueError('use --publish or --follow')
