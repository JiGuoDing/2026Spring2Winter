"""Pre-opening identity decisions on a fixed, explicitly scoped branch. Attach traffic last."""
from base import D,R,P,sha
from jan_ranges import read,save,encoded,digest
from datetime import datetime
from collections import Counter
from sample_design import bucket
from countercases29 import screen
from identity_bracket29 import source
import gzip,json,sys
HOME=P/'tail3108'
OUT=R/'admit_open29.json'
ROWS=HOME/'admit_open29.jsonl.gz'
MEMBERS=HOME/'admit_open29_additions.jsonl.gz'
PINS={
    'countercases29':'0256a0ae2f6aeb7b2f39adee5463d5e1baf1e5a29791685ad6dc2c94290aab12',
    'cross_open29':'d9a60665dbc0bfd7f1cfb3caeafae818450e252b8cad20d8d81055727dc328d2',
    'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
    'queue_jan_read29':'5068d3390f84300a6fdab337cac2007d19e54cc2eea9a414c5cea098a679a2ff',
    'anchor_restore29':'b8253a12fd483d02a07fc225af763fce208cde54648bee7b747d8fd46b8140f7',
    'identity_projection29':'2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
    'identity_heat29':'d65261cfdf3ca6215d047f215daec6a543c4b5788d0ba709fdde447f3f5ab9b6',
    'identity_seven29':'7b9598af0b70c6433d4178663bd18a88664b904d0cdfb029ac8ef809bb856740',
    'sampling_design':'cff351fce5dd8418b50b6475f3443fddf5dc3cb7779035178844b9bd05b847b6'}
def claims(q,x,annual):
    """No popularity, completeness, old-queue membership or post-opening feature is a predicate."""
    if not q['jan_ordinary'] or not q['dec_ordinary']:return 'role_branch'
    if screen(q)!='unique_same_head':return 'event_branch'
    if x['page_id']!=q['page_id'] or x['rev']!=q['jan_rev'] or x['ns']!=0 or x['title']!=q['jan_title']:return 'identity'
    if x['nbytes']!=q['jan_bytes'] or x['nbytes']<=0 or not x['jan_sha1']:return 'metadata'
    if not x['metadata_match'] or x['conflicts'] or x['payload_match'] is False:return 'contradiction'
    if x['rev'] in x['revision_action_hits']:return 'visibility_review'
    if x['chain'] not in ('stable','same_page_path') or x['dec_rev']!=q['dec_rev']:return 'chain'
    if x['chain']=='stable' and (x['rev']!=x['dec_rev'] or not q['stable']):return 'chain'
    if x['chain']=='same_page_path' and (not x['path_newest_first'] or x['path_newest_first'][0]!=x['rev']):return 'chain'
    if x['ts']>='2025-02-01':return 'time'
    if any(x[k]!=annual[k] for k in ('page_id','rev','parent','ts')) or annual['ties']!=1:return 'head'
    if annual['nbytes'] not in (-1,None,x['nbytes']) or annual['digest'] not in (None,x['jan_sha1']):return 'annual_contradiction'
    return 'supported'
def role(x,body):
    if not body:return 'body_not_observed'
    if not body['verified'] or any(x[k]!=body[k] for k in ('page_id','rev','nbytes','parent','ts')):return 'recheck'
    if body['digest']!=x['jan_sha1'] or not body['raw_sha256']:return 'recheck'
    if body['quality']=='ok' and body['kind']=='no_directive':return 'ordinary'
    return 'check_directive'
def traffic(x,t,seven,spec):
    assert t['page_id']==x['page_id'] and not t['conflicts']
    if not seven:
        assert t['same_basis'] and t['observed_days']==60 and t['finding']=='consistent' and t['last_day'] is None
        basis='same_identity_scores'
    else:
        assert t['evidence'] is None and seven['page_id']==x['page_id'] and seven['rev']==x['rev']
        assert seven['days']==60 and seven['observed_basis']
        t=seven;basis='raw_slice'
    v=t['visits'];s=t['same_title'];a=t['absent_id'];r=t['other_id']
    assert 0<=s<=v and min(a,r)>=0
    def band(n):return sum(n>=w for w in spec['views'])
    eligible_visits=v if r==0 else None
    quality='title_conflict' if r else ('sensitive' if not band(s)==band(v)==band(v+a) else 'robust')
    cell=bucket(datetime.fromisoformat(x['ts']),x['nbytes'],eligible_visits,spec)
    if not seven:assert quality==t['evidence'] and cell[2]==(-1 if t['heat_band'] is None else t['heat_band'])
    return dict(basis=basis,cell=cell,traffic_quality=quality,heat_input=eligible_visits,raw_visits=v,
                same_title=s,absent_id=a,other_id=r)
def make():
    assert __debug__
    for name,h in PINS.items():assert sha(R/(name+'.json'))==h
    report=lambda n:read(R/(n+'.json'))
    for n in ['cross_open29','countercases29']:
        assert sha(D/(n+'.py'))==report(n)['script']
    old=source('queue_map29','queue_map29.jsonl.gz','data_sha256')
    extra=source('cross_open29','cross_open29.jsonl.gz')
    checks=report('countercases29')
    annual=HOME/'identity_projection29.json.gz'
    assert sha(annual)==report('identity_projection29')[annual.name]
    raw=json.loads(gzip.decompress(annual.read_bytes()))
    ann={x['page_id']:x for x in raw};assert len(ann)==len(raw)
    cases={v['page_id']:v for v in checks['countercases']}
    independent={k for k,v in old.items() if screen(v)=='unique_same_head'}
    assert len(old)==3869 and len(independent)==1664
    assert not extra.keys()&cases.keys() and independent==extra.keys()|cases.keys()
    assert digest(''.join(str(k)+'\n' for k in sorted(extra)).encode())==checks['included_ids_sha256']
    one=source('queue_jan_read29','queue_jan29/checked.jsonl.gz')
    two=source('anchor_restore29','anchor_restore29/checks.jsonl.gz')
    assert not one.keys()&two.keys()
    bodies=one|two
    outcomes=[];kept={}
    for k,q in sorted(old.items()):
        block=screen(q);decision='separate_review';why=block;body_status='unassessed'
        if k in cases:
            assert cases[k]['rev']==q['jan_rev']
            why=cases[k]['reason']
        if k in extra:
            x=extra[k];why=claims(q,x,ann[k])
            body_status=role(x,bodies.get(k))
            if why=='supported' and body_status=='ordinary':
                decision='proposed_addition'
                kept[k]=dict(page_id=k,title=x['title'],ns=0,rev=x['rev'],parent=x['parent'],ts=x['ts'],
                    nbytes=x['nbytes'],jan_digest=x['jan_sha1'],body_sha256=bodies[k]['raw_sha256'],
                    body_source='queue_jan_read29' if k in one else 'anchor_restore29',chain=x['chain'],
                    events_payload='missing' if x['payload_match'] is None else 'matches',
                    earlier_historical_hold=q['identity_check'],annual_body=ann[k]['quality'],
                    prior_revision_log=x['revision_action_hits'],full_history_confirmed=False)
        outcomes.append(dict(page_id=k,opening_rev=q['opening_rev'],branch=block,decision=decision,reason=why,body_status=body_status))
    assert len(kept)==len(extra)==1625
    for f in ['rev','title']:assert len({r[f] for r in kept.values()})==len(kept)
    # Attach traffic only after identity checks have closed. No selection or replacement on heat.
    p=HOME/'identity_heat29_source.json.gz';assert sha(p)==report('identity_heat29')['source']
    measured=json.loads(gzip.decompress(p.read_bytes()))['rows']
    scores={x['page_id']:x for x in measured};assert scores.keys()==kept.keys() and len(measured)==len(kept)
    seven={x['page_id']:x for x in report('identity_seven29')['rows']}
    assert set(seven)==set(checks['earlier_hold_ids'])=={k for k,x in kept.items() if x['earlier_historical_hold']}
    report_spec=report('sampling_design')
    for k,x in kept.items():x.update(traffic(x,scores[k],seven.get(k),report_spec))
    return outcomes,list(kept.values())

def run(write):
    rows,adds=make()
    emit=lambda r:gzip.compress(b''.join(map(encoded,r)),mtime=0)
    content=emit(rows);additions=emit(adds)
    report=dict(inputs=PINS,script=sha(D/'admit_open29.py'),details_sha256=digest(content),addition_sha256=digest(additions),
        findings=Counter(r['reason'] for r in rows),decisions=Counter(r['decision'] for r in rows),
        stats={k:Counter(str(r[k]) for r in adds) for k in ('chain','events_payload','annual_body','earlier_historical_hold','traffic_quality','basis')},
        count=len(adds),neutral_to_traffic=True,earlier_log_flags=sum(bool(x['prior_revision_log']) for x in adds),
        membership_changed=False,draw_allowed=False,sample_drawn=False,integrated=False,post_roster_used=False,
        limits='Additive proposal for a quiet January branch. Neither a global acceptance of excluded IDs nor a release of complete revision history. No assumption of independent sources for matching digests.')
    if write:save(ROWS,content);save(MEMBERS,additions);save(OUT,encoded(report))
    assert ROWS.read_bytes()==content and MEMBERS.read_bytes()==additions and OUT.read_bytes()==encoded(report)
    print(report['decisions'],report['stats'],sha(OUT))
if __name__=='__main__':run(sys.argv[1:]==['--save'])
