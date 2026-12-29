"""Read back signed checkpoints on both hosts and independently recalculate all strata on gpu04."""
from frame_checkpoint29 import run,PINS,HOME,TOTAL,execute,R,D,sys,lock,save,encoded,read,sha,time,now
from archive_frame29 import pack,HOSTS

JOIN=r"""
sys.path.insert(0,'runtime/python313')
import duckdb
d=root/args['label']
assert digest(root/'childguard3108/combined.parquet')==args['frame_sha256']
assert digest(root/'exclusion3108/todo_safe.parquet')==args['todo']
p=d/(args['label']+'.jsonl.gz')
assert digest(p)==args['details']
db=duckdb.connect(config={'threads':3,'memory_limit':'6GB','temp_directory':''})
q=db.execute
q("create temp table delta as from read_json_auto(?,format='newline_delimited',sample_size=-1)",[str(p)])
assert q("select count(*),count(distinct page_id),count(distinct rev) from delta").fetchone()==(195312,)*3
assert q("select count(*) from delta join 'exclusion3108/todo_safe.parquet' using(page_id)").fetchone()==(0,)
q('''create temp table c as select b.page_id,b.rev,b.title,b.recency,b.size_bin,coalesce(b.heat_band,-1) as heat,
 b.body as prior,d.page_id is not null as linked,coalesce(d.body,b.body)='text_checked' as confirmed,
 coalesce(d.event<>'same_revision_owner_metadata_and_digest',false) as flagged
 from 'childguard3108/combined.parquet' b left join delta d using(page_id,rev)''')
assert q("select count(*),count(distinct page_id),count(distinct rev),count(distinct title) from c").fetchone()==(6945523,)*4
assert q("select count(*) from c where (prior='not_covered')<>linked").fetchone()==(0,)
assert q("select countif(confirmed) from c").fetchone()==(args['checked'],)
g=q('''select recency,size_bin,heat,count(*),countif(not confirmed),countif(flagged),
 countif(not confirmed and flagged),countif(not confirmed or flagged)
 from c group by all order by 1,2,3''').fetchall()
assert [list(r) for r in g]==args['cells']
print(json.dumps(dict(rows=6945523,joined=195312,missing_keys=0,checked=args['checked'],strata=len(g),
    overlaps_with_external_queue=0,draw_allowed=False)))
"""

def deliver(final,publish):
    label,dest,path=run(final,check=not publish)
    storage=R/(label+'_storage.json')
    meta=read(path)
    paths=[dest,path,D/'checkpoint_delivery29.py',D/'frame_checkpoint29.py',D/'archive_frame29.py',
           D/'test_checkpoint29.py',D/'jan_status29.py',D/'deliver_continuation.py',R/'continuation_distribution.json']
    if final:
        paths.extend([R/'opening_checked29_storage.json',R/'feb_store29.json',R/'feb_read29.json'])
    else:
        paths.extend([R/(name+'.json') for name in PINS])
        paths.extend([HOME/n for n in ['post_only29.jsonl.gz','reverse_opening29.jsonl.gz','jan_owner_path29.jsonl.gz',
                                      'jan_owner_clocks29.json.gz','jan_owner_evidence29.json.gz']])
        paths.append(R/'frame_strata29.csv')
        paths.extend(D/(n+'.py') for n in ['reverse_opening29','frame_after29','jan_event_details29','jan_owner_path29',
                            'tail_ties29','frame_strata29','test_tail_ties29','test_jan_owner_path29',
                            'test_jan_event_details29','test_frame_strata29'])
    files={p.name:p for p in paths}
    assert len(files)==len(paths)
    receipts={h:pack(h,label,files,publish and not storage.exists()) for h in HOSTS}
    base=read(R/'review_status3108.json')
    cells=[[r[k] for k in ('recency','size_bin','heat','population','body_open','event_flag','overlap','union')] for r in meta['cells']]
    result=execute('gpu04',JOIN,dict(label=label,frame_sha256=base['combined_sha256'],todo=base['todo_sha256'],
                 details=meta['details_sha256'],cells=cells,checked=meta['checked_same_frame']))
    doc=dict(receipts=receipts,recomputed=result,frame=sha(path),integrated=False,draw_allowed=False)
    if publish:save(storage,encoded(doc))
    assert read(storage)==doc
    print(now(),result,sha(storage))

if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    with lock('frame_delivery'):
        if sys.argv[1:]==['--follow']:
            t=time.monotonic()
            while not ((R/'feb_store29_progress.json').exists() and read(R/'feb_store29_progress.json')['closed']):
                if time.monotonic()-t>86400:raise TimeoutError('waiting for February storage')
                time.sleep(20)
            deliver(True,True)
        elif sys.argv[1:]==['--publish']:deliver(False,True)
        elif sys.argv[1:] in ([],['--feb']):deliver('--feb' in sys.argv,False)
        else:raise ValueError('bad arguments')
