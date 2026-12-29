"""Produce additive checkpoints on one fixed denominator. Never sample or set eligibility."""
from base import db,now
from jan_ranges import read,encoded,save,sha,digest,R,D,P
from jan_download29 import lock
from archive_frame29 import bundle
from candidate_merge29 import FRAME,HOME
from jan_reconcile29 import REFERENCE
from sample_design import quotas
from tail_frame_store29 import execute
from collections import Counter,defaultdict
import csv,sys,time,gzip,json

PINS={
    'frame_strata29':'78b09ad004a1fa8d5058f4057ababb7d7c642581412def84ef5734fd47c7bf69',
    'jan_extra29':'e9b13b907134f1b6fee3ee7415afe9c2496fb474b5285d40c68e6d7e4fac3756',
    'jan_extra29_storage':'85cd1d996dfb8dbceba45c02995e0a06c62143fc265f1afaa427587f747351b3',
    'jan_extra29_events':'43158a63c1208f8eaa875a90d81b1c468cce65a2fcdb3c2349b29dde339666a3',
    'jan_extra29_events_storage':'546281de1c14707c57277a9c5ad561c3cbd6c44d86dcde73f991350ca59f3dc2',
    'jan_owner_path29':'d08c909c09f4da532ce13ee3e036202ebb035c3ab341baa14f1e26a779ae4b92',
    'jan_event_details29':'420862e7c453bce24ee1e66a003ceb78a0ff6483cd856ff2f5bc197cbb3d0dd6',
    'tail_two_rosters29':'7f333e1b07045ed4f1dad0c92eb019dae6d10a58140201267159da2165c3fecd',
    'tail_ties29':'9c7844d92046a8fc351186826c7ba83fe32b7f007cd91ecc194cc0256ad6f319',
    'tail_frame29':REFERENCE,
    'reverse_opening29':'6f722b59cee338c807ae566cf131032f0a258dd912a17aff42b22c50a3ee47e5',
    'frame_after29':'6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76',
    'feb_targets29':'b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d',
    'jan_event_link29_storage':'62d73b36933beedb436ef2cfcdfcd5cac0e8242be4b916f56b845f7053badee0'}
MATCH='same_revision_owner_metadata_and_digest'
TOTAL=6945523
EXISTING=6750211

def records(f,h):
    assert sha(f)==h
    with gzip.open(f,'rb') as stream:
        for line in stream:yield json.loads(line)

def require_row(table,r):
    x=table[r['page_id']]
    if x['rev']!=r['rev']:raise ValueError('revision changed')
    return x

def apply_feb(x,r):
    if x['body']!='pending_february' or x['rev']!=r['rev'] or x['page_id']!=r['page_id']:
        raise ValueError('February evidence cannot replace an existing or different target')
    if r['assessment']=='exact_opening':
        if not (r['verified'] and r['event_digest_verified'] and r['index_title_matches']
                and r['kind']=='no_directive' and r['ts']<'2025-02-01'):
            raise ValueError('not a matching source record')
        x['body']='text_checked'
    else:x['body']='february_'+r['assessment']
    x['evidence_source']='february_exact_revision_lookup'

def expected(cells,pop,measure):
    q=quotas(pop,1_000_000)
    return round(sum(q[k]*cells[k][measure]/pop[k] for k in sorted(pop)),6)

def build(final):
    docs={}
    for n,h in PINS.items():
        path=R/(n+'.json');assert sha(path)==h,n
        docs[n]=read(path)
    files=docs['frame_strata29']['inputs']
    assert all(sha(D/f)==h for f,h in files.items())
    raw=json.loads(gzip.decompress((HOME/'candidate_inputs29.json.gz').read_bytes()))
    cols=raw['columns']
    features={v[0]:(v[cols.index('recency')],v[cols.index('size_bin')],-1 if v[cols.index('heat_band')] is None
                     else v[cols.index('heat_band')]) for v in raw['rows']}
    del raw
    table={}
    for r in records(FRAME,docs['tail_frame29']['overlay_sha256']):
        pid=r['page_id'];assert pid not in table
        table[pid]=dict(page_id=pid,rev=r['rev'],body=r['assessment'],prior=r['assessment'],
              evidence_source=r['scope'],event=None,diagnosis=None,history_flag=r['history_flag'])
    assert len(table)==195312 and table.keys()==features.keys()
    def stream(k):return records(HOME/k,files['private/tail3108/'+k])
    for r in stream('jan_reconcile29.jsonl.gz'):
        x=require_row(table,r)
        assert x['body']=='pending_january' and r['verified']
        x.update(body=r['assessment'],evidence_source='january',receipt=r['batch'])
    for r in stream('recovery29/jan_event_link29.jsonl.gz'):
        x=require_row(table,r)
        assert r['prior']==x['body'] and x['event'] is None and r['batch']==x['receipt']
        x['event']=r['event_check']
    assert Counter(r['body'] for r in table.values())==read(R/'jan_joint29_storage.json')['joined']['assessment']
    for r in docs['jan_owner_path29']['key_results']:
        x=require_row(table,r)
        assert x['event']=='owner_differs' and x['diagnosis'] is None
        x['diagnosis']=r['assessment']
    for r in docs['jan_event_details29']['rows']:
        x=require_row(table,r['event'])
        assert r['page_id']==r['event']['page_id'] and x['event']==r['event_check'] and x['diagnosis'] is None
        x['diagnosis']=r['classification']
    assert sum(v['diagnosis'] is not None for v in table.values())==243
    for r in docs['tail_ties29']['rows']:
        x=require_row(table,r)
        assert r['assessment']==x['body']
        if r['assessment']=='time_tie':
            assert r['ordered_head']==x['rev'] and r['body_evidence'] and not r['owner_review']
            x.update(body='text_checked',evidence_source='parent_order')
        else:assert r['owner_review'] and x['body']=='different_revision'
    for r in docs['tail_two_rosters29']['rows']:
        if r['assessment']!='review_mismatch':continue
        x=require_row(table,r)
        assert x['prior']=='review_mismatch' and x['event'] is None
        assert all(r[k] for k in ('both_rosters_match','bridge_quiet','history_projection_match',
                   'independent_event_match','event_title_and_namespace_match'))
        x.update(body='text_checked',evidence_source='two_rosters_and_event')
    extra=docs['jan_extra29']['sha256']
    statuses={}
    for r in records(HOME/'extra29/checks.jsonl.gz',extra['private/tail3108/extra29/checks.jsonl.gz']):
        x=require_row(table,r)
        assert x['body'] in ('length_mismatch','no_opening_record','different_revision') and r['verified']
        if r['assessment']=='text_checked':assert x['body']!='different_revision'
        else:assert r['assessment']=='hold_revision_conflict' and x['body']=='different_revision'
        x.update(body=r['assessment'],evidence_source='additional_january')
        statuses[r['page_id']]=r['assessment']
    for r in records(HOME/'extra29/crosscheck.jsonl.gz',docs['jan_extra29_events']['details_sha256']):
        x=require_row(table,r)
        assert x['event'] is None and r['body']==statuses.pop(r['page_id'])
        x.update(event=r['event'])
    assert not statuses
    for x in table.values():
        if x['body'] in ('january_version_not_substitutable','no_january_record','no_opening_record'):
            x['body']='pending_february'
    assert Counter(x['body'] for x in table.values())==dict(text_checked=192577,redirect=192,
                pending_february=2515,review_mismatch=27,hold_revision_conflict=1)
    feb=HOME/'feb29'
    fset=json.loads(gzip.decompress((feb/'targets.json.gz').read_bytes()))
    assert sha(feb/'targets.json.gz')==docs['feb_targets29']['target_sha256']
    assert {r['page_id']:r['rev'] for r in fset}=={p:x['rev'] for p,x in table.items() if x['body']=='pending_february'}
    if final:
        rep=read(R/'feb_read29.json')
        placement=read(feb/'placement.json')
        assert placement['report']==sha(R/'feb_read29.json') and placement['references']==PINS['feb_targets29']
        assert read(R/'feb_store29_progress.json')['archive']==sha(R/'feb_store29.json')
        assert read(R/'feb_store29_progress.json')['closed']
        for row in records(feb/'checks.jsonl.gz',rep['rows_sha256']):apply_feb(table[row['page_id']],row)
        assert all(r['body']!='pending_february' for r in table.values())
    return table,features

def summary(table,features):
    cells=defaultdict(Counter)
    with (R/'childguard3108_preview.csv').open(encoding='utf-8-sig') as src:
        pop={(r['recency'],int(r['size_bin']),int(r['heat_or_minus_one'])):int(r['pages']) for r in csv.DictReader(src)}
    assert sum(pop.values())==TOTAL and len(pop)==75
    q=quotas(pop,1000000)
    stats=Counter();by_source=Counter();events=Counter();flag=Counter()
    for pid,x in table.items():
        stats[x['body']]+=1
        if x['body']=='text_checked':by_source[x['evidence_source']]+=1
        if x['event']:events[x['event']]+=1
        body=x['body']!='text_checked'
        event=x['event'] not in (None,MATCH)
        a=dict(body_open=int(body),event_flag=int(event),overlap=int(body and event),union=int(body or event))
        flag.update(a);cells[features[pid]].update(a)
    assert sum(events.values())==31637 and flag['event_flag']==293 and flag['overlap']==28
    assert flag['union']==flag['event_flag']+flag['body_open']-flag['overlap']
    bins=[dict(recency=k[0],size_bin=k[1],heat=k[2],population=pop[k],design_preview=q[k],
               **{name:cells[k][name] for name in ('body_open','event_flag','overlap','union')}) for k in sorted(pop)]
    return dict(prior_checked=EXISTING,fixed_denominator=TOTAL,overlay_size=len(table),findings=stats,
        checked_same_frame=EXISTING+stats['text_checked'],checked_by_source=by_source,month_checks=events,
        flags=flag,projected_at_million={k:expected(cells,pop,k) for k in flag},cells=bins,
        separate_review_population=3869,draw_allowed=False,membership_changed=False,full_history=False,
        limits='Flags count absent opening confirmations and observed cross-event differences only. They are not all-site error counts. Resolved movement evidence remains visible in the comparison flags.')

def run(final,check=False):
    assert __debug__
    label='opening_feb29' if final else 'opening_checked29'
    dest=HOME/(label+'.jsonl.gz');path=R/(label+'.json')
    table,features=build(final)
    info=summary(table,features)
    payload=gzip.compress(b''.join(encoded(r) for pid,r in sorted(table.items())),compresslevel=4,mtime=0)
    info.update(details_sha256=digest(payload),script=sha(D/'frame_checkpoint29.py'),pins=PINS)
    if final:info['feb_storage_sha256']=sha(R/'feb_store29.json')
    if not check:save(dest,payload);save(path,encoded(info))
    assert dest.read_bytes()==payload and path.read_bytes()==encoded(info)
    print(label,info['checked_same_frame'],dict(info['flags']),info['projected_at_million'],sha(path),flush=True)
    return label,dest,path

if __name__=='__main__':
    with lock('frame29'):run('--feb' in sys.argv,'--check' in sys.argv)
