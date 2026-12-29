"""Compare already checked January evidence against the later roster. Never filter the frame with it."""
from jan_ranges import read,encoded,digest,save
from base import P,R,D,sha
from tail_frame_store29 import execute
from archive_frame29 import bundle
from collections import Counter,defaultdict
import json,gzip,sys
HOME=P/'tail3108'
SNAP=HOME/'identity_bracket29_feb.json.gz'
ROWS=HOME/'identity_bracket29.jsonl.gz'
OUT=R/'identity_bracket29.json'
ROSTER='34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a'
PINS=dict(identity_matrix29='75c33140c2d97139eb5e6c9c8f258565965625ceee63d17a58cd5406f59f7fb4',
   queue_jan_read29='5068d3390f84300a6fdab337cac2007d19e54cc2eea9a414c5cea098a679a2ff',
   queue_map29='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
   anchor_restore29='b8253a12fd483d02a07fc225af763fce208cde54648bee7b747d8fd46b8140f7',
   frame_after29='6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76')
QUERY=r"""
sys.path[:0]=['runtime/python313']
import duckdb
d=root/'rosters/feb01'
assert digest(d/'roster_verified.json')==args['roster']
meta=json.loads((d/'roster_verified.json').read_bytes())
assert meta['complete'] and meta['dump_footer'].endswith('2025-02-01  9:31:21')
paths=[]
for k,h in meta['parts'].items():
    assert digest(d/k)==h
    paths.append(str(d/k))
c=duckdb.connect(config={'threads':1,'memory_limit':'2GB','temp_directory':''})
cur=c.execute('''select page_id,ns,title,rev,is_redirect,is_wikitext,nbytes from read_parquet(?)
 where page_id in (select unnest(?)::bigint) or rev in (select unnest(?)::bigint) order by page_id''',
 [paths,args['ids'],args['revisions']])
fields=[v[0] for v in cur.description]
print(json.dumps([dict(zip(fields,r)) for r in cur.fetchall()]))
"""
def source(name,file,key='details_sha256'):
    p=HOME/file
    assert sha(p)==read(R/(name+'.json'))[key]
    with gzip.open(p,'rb') as f:rows=list(map(json.loads,f))
    idx={r['page_id']:r for r in rows}
    assert len(rows)==len(idx)
    return idx

def category(x,z):
    if not z:return 'absent'
    assert z['page_id']==x['page_id']
    if z['ns']!=0:return 'not_main'
    if z['is_redirect']:return 'redirect'
    if not z['is_wikitext'] or z['nbytes']<=0:return 'not_ordinary'
    if x['opening_rev'] is None:return 'no_opening_revision'
    if x['opening_rev']!=z['rev']:return 'revision_differs'
    if z['rev']!=x['jan_rev']:return 'same_opening_revision_only'
    if x['jan_ns']!=z['ns'] or x['jan_title']!=z['title']:return 'same_revision_labels_differ'
    if x['jan_bytes']!=z['nbytes']:return 'same_revision_size_differs'
    return 'same_revision_label_length'

def run(write):
    assert __debug__
    for k,h in PINS.items():assert sha(R/(k+'.json'))==h
    ids=source('queue_map29','queue_map29.jsonl.gz','data_sha256')
    matrix=source('identity_matrix29','identity_matrix29.jsonl.gz')
    january=source('queue_jan_read29','queue_jan29/checked.jsonl.gz')
    anchor=source('anchor_restore29','anchor_restore29/checks.jsonl.gz')
    assert not january.keys()&anchor.keys() and ids.keys()==matrix.keys() and len(ids)==3869
    bodies=january|anchor
    assert len(bodies)==1845 and bodies.keys()<=ids.keys()
    args=dict(roster=ROSTER,ids=sorted(ids),revisions=sorted({v for x in ids.values() for v in [x['jan_rev'],x['opening_rev']] if v}))
    controls=dict(params=digest(encoded(args)),query=digest(QUERY.encode()))
    if not SNAP.exists():
        assert write
        data=execute('gpu04',QUERY,args)
        save(SNAP,gzip.compress(encoded(dict(controls=controls,records=data)),mtime=0))
    src=json.loads(gzip.decompress(SNAP.read_bytes()));assert src['controls']==controls
    later={x['page_id']:x for x in src['records']}
    assert len(later)==len(src['records'])
    revs=defaultdict(list)
    for x in later.values():
        revs[x['rev']].append(x['page_id'])
    held=[later[k] for k in ids if k in later]
    assert [len(ids),len(held),sum(x['ns']==0 and x['is_redirect'] for x in held),
            sum(x['ns']==0 and not x['is_redirect'] and x['is_wikitext'] and x['nbytes']>0 for x in held)]==read(R/'frame_after29.json')['held_count_found_redirect_article']
    rows=[]
    for k,x in sorted(ids.items()):
        m=matrix[k];body=bodies.get(k)
        assert (x['jan_rev'],x['opening_rev'])==(m['jan_rev'],m['opening_rev'])
        if body:
            assert body['verified'] and body['reason']=='ok' and body['kind']=='no_directive' and body['quality']=='ok'
            assert x['jan_ordinary'] and (x['jan_rev'],x['jan_bytes'])==(body['rev'],body['nbytes'])
        # Form the group using January evidence and pre-opening events alone.
        prior='no_snapshot_in_this_pair'
        if body:
            prior='other_review'
            if m['classification'] in ('aligned_identity_annual_body_missing','monthly_payload_incomplete','annual_body_unavailable'):
                assert x['jan_rev']==x['opening_rev'] and x['quality']=='missing' and x['ties']==1
                assert all(x[t]==0 for t in ['bridge_events','children','lifecycle_events','other_claims'])
                prior='stable_revision' if k in january else 'changed_since_december'
        rows.append(dict(page_id=k,group=prior,prior=m['classification'],fixed=m['in_fixed'],
           jan_rev=x['jan_rev'],opening_rev=x['opening_rev'],jan_sha256=body['raw_sha256'] if body else None,
           later=category(x,later.get(k)),later_rev=later[k]['rev'] if k in later else None,
           later_other_ids_for_january=[i for i in revs.get(x['jan_rev'],[]) if i!=k],
           later_other_ids_for_opening=[i for i in revs.get(x['opening_rev'],[]) if i!=k]))
    def stats(rs):
        return dict(n=len(rs),fixed=sum(x['fixed'] for x in rs),post=Counter(x['later'] for x in rs),
            later_other_owner_jan=sum(bool(x['later_other_ids_for_january']) for x in rs),
            later_other_owner_opening=sum(bool(x['later_other_ids_for_opening']) for x in rs))
    result={g:stats([r for r in rows if r['group']==g]) for g in sorted({x['group'] for x in rows})}
    focus=stats([r for r in rows if r['group'] in ('stable_revision','changed_since_december')])
    raw=gzip.compress(b''.join(encoded(x) for x in rows),mtime=0)
    doc=dict(all=stats(rows),groups=result,same_revision_january_body_annual_missing=focus,
       roster=ROSTER,bindings=PINS,source=sha(SNAP),details_sha256=digest(raw),script=sha(D/'identity_bracket29.py'),
       membership_changed=False,used_for_selection=False,integrated=False,draw_allowed=False,
       limits='Post-opening comparison only. Export times differ. No independent digest in page table. Annual history remains incomplete.')
    if write:save(ROWS,raw);save(OUT,encoded(doc))
    assert ROWS.read_bytes()==raw and OUT.read_bytes()==encoded(doc)
    print(focus,sha(OUT),flush=True)
    files=[SNAP,ROWS,OUT,D/'identity_bracket29.py',D/'test_identity_bracket29.py']
    print(bundle('identity_bracket29',{p.name:p for p in files},write,R/'identity_bracket29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
