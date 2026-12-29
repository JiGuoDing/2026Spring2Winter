"""Immutable one-row-per-missing-page overlay. Does not change eligibility or draw."""
from collections import Counter,defaultdict
import gzip,csv,hashlib,json,io
from base import P,R,D,db,sha
from jan_ranges import encoded,save,read
from tail_candidate_inputs29 import OUT,SUMMARY,pins
from redirect_source import classify

HOME=P/'tail3108'
FRAME=HOME/'tail_frame29.jsonl.gz'
REPORT=R/'tail_frame29.json'
BOUND={'candidate_inputs29':'c422de259d9abd7e507f93c29f9b68a37a357f95b9373d88ff387aa924c08435',
       'tail_projection3108':'5aee2ced7675f4e82060d6996c1340d40dcf39bf85838de9e9bd9bbc45cfc486',
       'tail_window3108':'2fa1cd2e524373fd5df9e89fb2e8a91c27df19d5a3545402dbeec62a51ead5a3',
       'historical_exception':'ddb92a763d5d4cb5dbe26c9d729343b7c855f1f90f4751e10038bfcb3afcb1c8',
       'tail_recovery3108':'2d5b80fa9769ee5b1cbefa446f17226a9ac565319922ebbb6df2db757b58fba2',
       'review_status3108':'2bf2f4b03e383736bfd15ec5e3a31ecf2c64d02571435da727afb9db81fd5973'}

def assess(p,x):
    """Same revision guard as node_refresh, with explicit missing and invalid evidence."""
    if x['page_id']!=p['page_id']:raise ValueError('page mismatch')
    if x['rev'] is None:return 'no_opening_record'
    if x.get('ties')!=1:return 'time_tie'
    if x['rev']!=p['rev']:return 'different_revision'
    if x['nbytes']!=p['nbytes']:return 'length_mismatch'
    if x['quality']!='ok' or not x['digest']:return 'missing_or_bad'
    t=str(x['ts'])
    if not x['ts'] or t>='2025-02-01':return 'invalid_time'
    if t>='2025-01-22' and (p['event_ts'],p['event_parent'],p['event_bytes'],p['event_hash'])!=(
            t,x['parent'],x['nbytes'],x['digest']):return 'event_mismatch'
    if p['cohort'] in ('reviewed','guard','restored') and (p['review_ts'],p['review_parent'],p['review_hash'],p['review_rev'])!=(
            t,x['parent'],x['digest'],x['rev']):return 'review_mismatch'
    if x['kind'] in ('direct','qualified'):return 'redirect'
    return 'text_checked' if x['kind']=='no_directive' else 'uncertain'

def opening_exception(doc):
    f=P/'historical_exception/opening.wiki'
    data=f.read_bytes()
    assert sha(f)==doc['body_sha256'] and len(data)==doc['body_bytes']
    assert int(doc['revision_sha1'],36)==int(hashlib.sha1(data).hexdigest(),16)
    assert doc['verified_index'] and doc['model']=='wikitext' and not doc['redirect']
    return dict(page_id=doc['page_id'],rev=doc['rev'],parent=int(doc['parent']),ts=doc['ts'][:-1].replace('T',' '),
                nbytes=len(data),quality='ok',digest=doc['revision_sha1'],kind=classify(data.decode())[0],ties=1)

def bound():
    for k,v in BOUND.items():assert sha(R/(k+'.json'))==v,k
    assert sha(D/'node_refresh.py')=='abd63144c40e63a1cb96135fc3caff3be165e6b892697d3c22ff346432a83702'
    assert sha(OUT)==read(SUMMARY)['data_sha256']
    data=json.loads(gzip.decompress(OUT.read_bytes()))
    assert data['pins']==pins()==read(SUMMARY)['pins'] and data['columns']==read(SUMMARY)['columns']
    assert len(data['rows'])==195312
    return data

def january_routes():
    expected=read(R/'tail_recovery3108.json')
    lookup={}
    for group in ('legacy','ordinary','unrouted'):
        path=HOME/('january_'+group+'.csv.gz')
        assert sha(path)==expected['inputs'][path.relative_to(D).as_posix()]
        with gzip.open(path,'rt',encoding='utf8',newline='') as f:
            for r in csv.DictReader(f):
                pid=int(r['page_id'])
                assert pid not in lookup and r['cohort']==group
                lookup[pid]=(int(r['rev']),r['january_status'])
    assert len(lookup)==39243
    return lookup

def source_rows():
    item=read(R/'tail_projection3108.json')['files']['review']
    f=D/item['path'];assert sha(f)==item['sha256']
    con=db(threads=1)
    try:
        c=con.execute("select * from read_parquet(?) where need='pending' order by page_id",[str(f)])
        fields=[col[0] for col in c.description]
        while batch:=c.fetchmany(2048):
            for values in batch:yield dict(zip(fields,values,strict=True))
    finally:con.close()

def compare():
    data=bound()
    window=read(R/'tail_window3108.json')
    flagged=set(window['candidate_pages'])
    old=january_routes()
    exc=opening_exception(read(R/'historical_exception.json'))
    last=0
    for row,x in zip(data['rows'],source_rows(),strict=True):
        p=dict(zip(data['columns'],row,strict=True));pid=p['page_id']
        assert pid>last and pid==x['page_id'] and p['rev']==x['candidate_rev']
        last=pid
        reason=assess(p,x)
        route=x['scope']
        if pid in old:
            rev,state=old.pop(pid)
            assert rev==p['rev'] and route in ('legacy','not_targeted')
            if pid==exc['page_id']:
                assert state=='same_revision_plain' and route=='not_targeted'
                reason=assess(p,exc);route='snapshot_exception'
            elif x['comparison'] in ('absent','unreadable','not_targeted'):
                reason={'different_revision':'january_version_not_substitutable','absent':'no_january_record',
                        'same_revision_plain':'pending_january'}[state]
        else:assert route not in ('legacy','not_targeted')
        split=pid in flagged
        if split:
            info=window['pages'][str(pid)]
            assert info['candidate_revision']==x['rev'] and info['experiment']['ordered_replay']
            assert info['window']['ordered_replay'] and x['history_state']=='split_history_flagged'
            flagged.remove(pid)
        else:assert route!='split_page'
        yield dict(page_id=pid,rev=p['rev'],scope=route,assessment=reason,projection=x['comparison'],
                   source_job=x['source_job'],history_flag=split,in_fixed=bool(x['in_fixed']),
                   cohort=p['cohort'],heat_evidence=p['evidence'],heat_band=p['heat_band'],
                   visits=p['visits'],same_title=p['same_title'])
    assert not old and not flagged

def run():
    if not __debug__:raise RuntimeError('assertions required')
    stats=Counter();by_scope=defaultdict(Counter);heat=defaultdict(Counter);fixed=Counter()
    history=Counter();buf=io.BytesIO()
    with gzip.GzipFile(fileobj=buf,mode='wb',compresslevel=3,mtime=0) as out:
        for row in compare():
            k=row['assessment']
            stats[k]+=1;by_scope[row['scope']][k]+=1;heat[row['heat_evidence']][k]+=1
            if row['in_fixed']:fixed[k]+=1
            if row['history_flag']:history[k]+=1
            out.write(encoded(row))
    assert sum(stats.values())==195312 and stats['pending_january']==30997 and sum(history.values())==3
    save(FRAME,buf.getvalue())
    with gzip.open(FRAME,'rb') as f:
        assert Counter(json.loads(line)['assessment'] for line in f)==stats
    prior=read(R/'review_status3108.json')
    assert prior['rows']==6945523 and prior['bodies']=={'text_checked':6750211,'not_covered':195312}
    n=stats['text_checked']
    report=dict(inputs=BOUND,script=sha(D/'candidate_merge29.py'),prior=prior['bodies'],fixed_denominator=prior['rows'],
                checked_same_frame=6750211+n,still_to_explain=195312-n,assessment=stats,by_scope=by_scope,
                by_heat_evidence=heat,flagged_history=history,in_fixed=fixed,overlay_sha256=sha(FRAME),
                scope='Exact opening bodies only. No eligibility, full-history or identity resolution implied.',
                prior_review_queue_separate=prior['all_queues'],integrated=False,draw_allowed=False)
    save(REPORT,encoded(report))
    print(dict(stats),dict(history),dict(fixed),sha(REPORT))

if __name__=='__main__':run()
