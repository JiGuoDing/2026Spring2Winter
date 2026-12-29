"""Separate source directives from unconfirmed bodies under the original denominator and design."""
from frame_checkpoint29 import MATCH,HOME,R,D,sha,read,encoded,digest,save,records,lock,gzip,json,Counter,defaultdict,sys
from archive_frame29 import bundle
from build_status29 import archived
OUT=R/'opening_roles29.json'
STORE=R/'opening_roles29_storage.json'
DETAIL=HOME/'opening_roles29.jsonl.gz'
BOUND={
    'opening_feb29_storage':'6102530f468dca8368fb78c050bdb2f078f36d2b35eaaf0b95671e94d635ea2a',
    'opening_redirect29':'58c187892e7fe78ae218fbb72b27f5692012902688b05c53d63baf3ba2c768a9',
    'feb_successors29':'5f94d8a3f20fb75d73330b4dd7ffbba06e6b40fad9f055328481e77a0a36f7f6',
    'feb_read29':'a7e23b14e102f666d39a20272326758b47e615b141aeea771721cabc0d3e1ceb',
    'opening_diagnostics29_storage':'93225cb7e6e9e7cb9210b68a1e19b98d475b1512a436deeca5d063872914b9e5'}

def role(row,early,feb):
    status=row['body'];p=row['page_id']
    if status=='text_checked':return 'ordinary_evidence'
    if status=='redirect':r=early[p]
    elif status=='february_redirect_marker':
        r=feb[p]
        if not (r['assessment']=='redirect_marker' and r['event_digest_verified'] and r['index_title_matches']):
            raise ValueError('redirect was not verified against expected event')
    else:return 'unresolved'
    if not (r['rev']==row['rev'] and r['ts']<'2025-02-01' and r['kind'] in ('direct','qualified') and r['digest']):
        raise ValueError('redirect source missing')
    return 'redirect_evidence'

def run(publish):
    assert __debug__ and archived(R)['name']=='opening_feb29'
    for k,v in BOUND.items():assert sha(R/(k+'.json'))==v
    def info(k):return read(R/(k+'.json'))
    meta=info('opening_feb29')
    early={r['page_id']:r for r in info('opening_redirect29')['rows']}
    feb={r['page_id']:r for r in records(HOME/'feb29/checks.jsonl.gz',info('feb_read29')['rows_sha256'])}
    successors={r['page_id']:r for r in records(HOME/'feb_successors29.jsonl.gz',info('feb_successors29')['details_sha256'])}
    assert not early.keys() & feb.keys()
    assert {p for p,r in feb.items() if r['assessment']=='revision_mismatch'}==successors.keys()
    features=HOME/'candidate_inputs29.json.gz'
    assert sha(features)==info('candidate_inputs29')['data_sha256']
    src=json.loads(gzip.decompress(features.read_bytes()))
    cols=src['columns']
    attrs={r[0]:(r[cols.index('rev')],r[cols.index('recency')],r[cols.index('size_bin')],r[cols.index('heat_band')]) for r in src['rows']}
    stats=Counter(ordinary_evidence=meta['prior_checked']);groups=defaultdict(Counter);flags=[];seen=set()
    for r in records(HOME/'opening_feb29.jsonl.gz',meta['details_sha256']):
        p=r['page_id'];rev,recency,size,heat=attrs[p];heat=-1 if heat is None else heat
        assert rev==r['rev'] and p not in seen
        seen.add(p)
        result=role(r,early,feb)
        stats[result]+=1
        review=r['event'] not in (None,MATCH)
        if result=='ordinary_evidence' and not review:continue
        assert result!='redirect_evidence' or not review
        cell=groups[recency,size,heat]
        cell[result]+=1;cell['event_flag']+=int(review)
        flags.append(dict(page_id=p,rev=rev,recency=recency,size_bin=size,heat=heat,role=result,body=r['body'],
                          event=r['event'],post_diagnostic=successors.get(p,{}).get('reason')))
    assert seen==attrs.keys() and len(flags)==meta['flags']['union'] and sum(stats.values())==meta['fixed_denominator']
    strata=[];by_heat=defaultdict(Counter);proj=Counter()
    for row in meta['cells']:
        heat=row['heat'];cell=groups[row['recency'],row['size_bin'],heat]
        assert row['body_open']==cell['redirect_evidence']+cell['unresolved']
        assert row['event_flag']==cell['event_flag'] and row['union']==cell['ordinary_evidence']+row['body_open']
        c=dict(redirect=cell['redirect_evidence'],unresolved=cell['unresolved'],ordinary_with_event_difference=cell['ordinary_evidence'])
        strata.append(dict(**row,**c))
        by_heat[heat].update(**c,candidates=row['population'],design_preview=row['design_preview'])
        for k,v in c.items():proj[k]+=v*row['design_preview']/row['population']
    assert round(sum(proj.values()),6)==meta['projected_at_million']['union']
    payload=gzip.compress(b''.join(encoded(r) for r in flags),mtime=0)
    doc=dict(roles=stats,unresolved_by_reason=Counter(r['body'] for r in flags if r['role']=='unresolved'),
        observed_flags=len(flags),groups_by_heat=by_heat,cells=strata,conditional_expected={k:round(v,6) for k,v in proj.items()},
        signed_checkpoint=sha(R/'opening_feb29.json'),bound=BOUND,features_sha256=sha(features),script=sha(D/'opening_roles29.py'),
        details_sha256=digest(payload),draw_allowed=False,integrated=False,membership_changed=False,full_history=False,
        limits='Fixed denominator. Source role, lifetime and redirect target validity differ. Post-diagnostic links do not recover a body. Event differences were checked on a subset.')
    if publish:save(DETAIL,payload);save(OUT,encoded(doc))
    assert DETAIL.read_bytes()==payload and OUT.read_bytes()==encoded(doc)
    print(stats,doc['conditional_expected'],sha(OUT),flush=True)
    files=[DETAIL,OUT,HOME/'feb_successors29.jsonl.gz',D/'feb_successors29.py',D/'opening_roles29.py',D/'test_opening_roles29.py']
    files.extend(R/(k+'.json') for k in BOUND)
    print(bundle('opening_roles29',{p.name:p for p in files},publish,STORE))
if __name__=='__main__':
    with lock('opening_roles'):run(sys.argv[1:]==['--publish'])
