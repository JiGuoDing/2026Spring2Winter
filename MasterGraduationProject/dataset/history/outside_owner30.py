"""Check dated anchors *before* consulting archived traffic for the additional five external holds."""
from base import R,D,sha
from identity_bracket29 import HOME,source,execute
from identity_heat29 import QUERY,FILES
from jan_ranges import save,encoded,read,digest
from sample_design import bucket
from datetime import datetime
import json,gzip,sys
SOURCE=HOME/'outside_owner30_source.json.gz'
OUT=R/'outside_owner30.json'
DETAIL=HOME/'outside_owner30.jsonl.gz'
def prepare():
    assert sha(R/'owner_bridge30.json')=='de6e58078a970bbb814a0795ee57b0f0e3d7724e38c0ab674cb68025cb229ade'
    own=source('owner_bridge30','owner_bridge30.jsonl.gz')
    c=source('queue_map29','queue_map29.jsonl.gz','data_sha256')
    b=source('queue_jan_read29','queue_jan29/checked.jsonl.gz')|source('anchor_restore29','anchor_restore29/checks.jsonl.gz')
    ids=sorted(p for p,x in own.items() if x['group']=='outside32' and x['pre']['separation']=='quiet_two_heads')
    assert len(ids)==5
    old=source('admit_open29','admit_open29_additions.jsonl.gz','addition_sha256')
    items=[]
    for p in ids:
        v=c[p];x=b[p]
        assert v['jan_rev']==v['opening_rev']==v['dec_rev']==own[p]['rev']==x['rev'] and v['ties']==1
        assert v['dec_ordinary'] and v['jan_ordinary'] and not v['in_fixed']
        assert x['nbytes']==v['jan_bytes'] and x['verified'] and x['kind']=='no_directive' and x['quality']=='ok'
        items.append([p,v['jan_title'],x['rev'],x['nbytes']])
    for i,k in enumerate(('page_id','title','rev')):
        assert len({x[i] for x in items}|{x[k] for x in old.values()})==1630
    daily=read(R/'scopeWindow60.json')['report']
    files=dict(FILES);files['scope72/candidates.parquet']=daily['inputs']['scope']
    assert daily['complete_calendar'] and len(daily['days'])==60 and daily['sha256']==files['scopeWindow60/scores.parquet']
    return dict(files=files,items=items,query=digest(QUERY.encode())),b
def extract():
    cfg,_=prepare()
    if not SOURCE.exists():
        rows=execute('gpu04',QUERY,cfg)
        save(SOURCE,gzip.compress(encoded(dict(args=cfg,rows=rows)),mtime=0))
    s=json.loads(gzip.decompress(SOURCE.read_bytes()))
    assert cfg==s['args']
    print(sha(SOURCE),[(x['page_id'],x['same_basis'],x['evidence'],x['conflicts']) for x in s['rows']])
def finalize(write):
    assert __debug__ and sha(SOURCE)=='545a370f7a78fe5c86302a7b35fb16432e25ad90874366100e01f056e07ae647'
    cfg,b=prepare()
    s=json.loads(gzip.decompress(SOURCE.read_bytes()))
    assert s['args']==cfg
    specs=read(R/'sampling_design.json')
    items=[]
    for (pid,title,rev,size),score in zip(cfg['items'],s['rows'],strict=True):
        assert score['page_id']==pid and score['same_basis'] and not score['conflicts']
        assert score['observed_days']==60 and score['last_day'] is None and score['finding']=='consistent'
        assert score['other_id']==0 and score['evidence'] in ('robust','sensitive')
        x=b[pid];cell=bucket(datetime.fromisoformat(x['ts']),size,score['visits'],specs)
        assert cell[2]==score['heat_band']
        items.append(dict(page_id=pid,rev=rev,title=title,nbytes=size,ts=x['ts'],cell=cell,
                          digest=x['digest'],body_sha256=x['raw_sha256'],evidence=score['evidence'],
                          visits=score['visits'],monthly_owner_disputed=True,eligible=False))
    raw=gzip.compress(b''.join(map(encoded,items)),mtime=0)
    d=dict(scope=5,qualified_for_sensitivity=5,source_sha256=sha(SOURCE),details_sha256=digest(raw),
           script=sha(D/'outside_owner30.py'),parents={n:sha(R/(n+'.json'))for n in [
           'sampling_design','owner_bridge30','queue_map29','queue_jan_read29','anchor_restore29','admit_open29']},
           cells=[r['cell'] for r in items],draw_allowed=False,membership_changed=False,integrated=False,
           limits='Same narrow pre-opening rule as disputed members inside. Additive counterfactual only; absence of a competing dated head does not rule out a transfer.')
    if write:save(DETAIL,raw);save(OUT,encoded(d))
    assert DETAIL.read_bytes()==raw and OUT.read_bytes()==encoded(d)
    print(sha(OUT),d['cells'])
if __name__=='__main__':
    if sys.argv[1:]==['--extract']:extract()
    else:finalize(sys.argv[1:]==['--save'])
