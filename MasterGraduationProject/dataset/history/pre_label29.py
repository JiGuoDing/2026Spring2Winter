"""Resolve tied creation metadata and name transitions with dated pre-opening logs."""
import gzip,json,sys
from collections import Counter
from prior_role29 import SRC,OUT as PRIOR,ROOT,refs,sha,digest,encoded,read,save,LEDGER,P,D,R
LOG=P/'moves27/log.jsonl.gz'
ROWS=ROOT/'pre_label29.jsonl.gz'
OUT=R/'pre_label29.json'
def classify(t,pre,events,logs):
    if pre=='unique_terminal':return 'unique_terminal',None
    if pre not in ('label','later_or_tied_action'):return 'hold',None
    pid=t['page_id'];rev=t['rev'];when=t['ts'];title=t['title'].replace(' ','_')
    edits=[e for e in events if e['entity']=='revision' and e['rev']==rev]
    if len(edits)!=1:return 'hold',None
    head=edits[0]
    if (head['action'],head['page_id'],head['ts'],head['parent'],head['nbytes'],head['content_hash'])!=(
            'create',pid,when,t['parent'],t['nbytes'],t['expected_digest']):return 'hold',None
    if any(e['entity']=='revision' and e['parent']==rev for e in events):return 'hold',None
    if any(e['ts']>=when and e['page_id']!=pid and e['ns']==0 and e['title']==title for e in events):return 'hold',None
    extras=[e for e in events if e['page_id']==pid and e['ts']>=when and e!=head]
    if head['parent']==0 and head['ns']==0 and head['title']==title and len(extras)==2 and (
        {x['action'] for x in extras}=={'create','create-page'} and
        all(x['entity']=='page' and x['ts']==when==x['created'] and x['ns']==0 and
            x['title']==title and x['rev'] is None for x in extras)):
        return 'paired_creation',None
    if len(extras)!=1:return 'hold',None
    move=extras[0]
    if (move['entity'],move['action'],move['ns'],move['title'])!=('page','move',0,title) or move['ts']>='2025-02-01':return 'hold',None
    if head['title']==title and head['ns']==0:
        parents=[e for e in events if e['entity']=='revision' and e['rev']==head['parent'] and
                 e['page_id']==pid and e['ts']<=when]
        if len(parents)!=1:return 'hold',None
        start=parents[0]
    else:start=head
    if start['ns'] not in (0,2,118):return 'hold',None
    earlier={0:'',2:'User:',118:'Draft:'}[start['ns']]+start['title']
    match=[v for v in logs if v['kind']=='move' and v['associated']==rev and v['at_utc']==move['ts']
        and v['src']==earlier and v['dst']==title]
    if len(match)!=1:return 'hold',None
    return 'logged_move',match[0]['log_id']

def run(write):
    assert __debug__ and sha(PRIOR)=='a5eec3a9b2bcb469d80879b953b3539b3b55b9c7b98c0a174afed22c6955748b'
    assert sha(LOG)==read(R/'moves27.json')['sha256']=='8bb7382be1e34d842e345a607ba3a386623f0b2d2794b9119283c62a3c466b64'
    info=read(PRIOR);assert sha(LEDGER)==info['details_sha256'] and sha(SRC)==info['inputs']
    with gzip.open(LEDGER) as f:cases=list(map(json.loads,f))
    targets=refs();revs={x['rev'] for x in cases if x['status']!='unique_terminal'}
    events={e['source_row']:e for e in json.loads(gzip.decompress(SRC.read_bytes()))['events']}
    with gzip.open(LOG) as f:logs=[e for e in map(json.loads,f) if e['associated'] in revs and e['at_utc']<'2025-02-01']
    rows=[]
    for x in cases:
        key=x['page_id'];t=targets[key];a=x['status']
        assert t['rev']==x['rev']
        status,log=classify(t,a,[events[i] for i in x['linked_rows']],logs)
        rows.append(dict(page_id=key,rev=t['rev'],prior=a,status=status,log=log))
    assert len(rows)==len({x['page_id'] for x in rows})==271
    raw=gzip.compress(b''.join(map(encoded,rows)),mtime=0)
    doc=dict(inputs=sha(PRIOR),log=sha(LOG),script=sha(D/'pre_label29.py'),details_sha256=digest(raw),
        counts=Counter(x['status'] for x in rows),draw_allowed=False,integrated=False,
        limits='Dated head and final label only. No evidence from February events. A moved source is not relabeled retroactively.')
    if write:save(ROWS,raw);save(OUT,encoded(doc))
    assert ROWS.read_bytes()==raw and OUT.read_bytes()==encoded(doc)
    print(doc['counts'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
