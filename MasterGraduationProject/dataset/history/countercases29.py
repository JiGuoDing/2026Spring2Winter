"""Audit 3,869 held cases. Identity uses dated metadata, never body availability or traffic."""
import gzip,hashlib,json,sys
from collections import Counter,defaultdict
from pathlib import Path

D=Path(__file__).resolve().parent
HOME=D/'private/tail3108'
R=D/'results'
OUT=R/'countercases29.json'
PINS={
 'queue_map29':'8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8',
 'stable_identity29':'a8ced2d4c74d8a92ec8457c6da4c8615179771f9aa11acdc83b0338581a87707',
 'stable_identity29_parents':'8febc033de9a5b5ef85ff1673dc17f60ac86d299c61b1565079dc32b02dc959a',
 'queue_jan_evidence29':'ba74283806f5d73eef992864a672f9e9982749b9bab730976d0c0cfc001b3f04',
 'identity_heat29':'d65261cfdf3ca6215d047f215daec6a543c4b5788d0ba709fdde447f3f5ab9b6',
 'identity_seven29':'7b9598af0b70c6433d4178663bd18a88664b904d0cdfb029ac8ef809bb856740',
 'anchor_identity29':'b1f331f4090b9522e0a617ef2e3dbc6e84cbb269d43bd3c2de2c7d4f588a51c9',
 'identity_projection29':'2a5dc61998929ac627bbfffee4bf2e79a418dad0cd2229b172562a019970c2ae',
 'identity_matrix29':'75c33140c2d97139eb5e6c9c8f258565965625ceee63d17a58cd5406f59f7fb4',
 'queue_jan_read29':'5068d3390f84300a6fdab337cac2007d19e54cc2eea9a414c5cea098a679a2ff',
 'anchor_restore29':'b8253a12fd483d02a07fc225af763fce208cde54648bee7b747d8fd46b8140f7'}
FLAGS=('children','bridge_events','lifecycle_events','other_children','other_claims','title_collision','revision_collision')
START='2024-12-01'
END='2025-02-01'
def sha(b):return hashlib.sha256(b).hexdigest()
def checked(p,h):
    data=p.read_bytes()
    assert sha(data)==h,p
    return data
def unique(rows):
    index={x['page_id']:x for x in rows}
    assert len(index)==len(rows)
    return index
def flat(name,h):
    return unique([json.loads(x) for x in gzip.decompress(checked(HOME/(name+'.jsonl.gz'),h)).splitlines()])
def read(name,h):
    return json.loads(gzip.decompress(checked(HOME/(name+'.json.gz'),h)))
def screen(x):
    if not x['jan_ordinary']:return 'no_ordinary_january_anchor'
    if any(x[k] for k in FLAGS):return 'replay_required'
    if x['opening_rev'] is None:return 'no_annual_head'
    if x['ties']!=1:return 'same_second_revisions'
    if x['opening_rev']!=x['jan_rev']:return 'head_differs'
    return 'unique_same_head'
def group(xs,k):
    g=defaultdict(list)
    for x in xs:g[x[k]].append(x)
    return g
def check_path(q,events):
    """Walk backwards including export overlap. Do not discard a branch as an older edit."""
    end=q['jan_rev'];dec=q['dec_rev'];last=END
    rem={e['rev']:e for e in events}
    assert len(rem)==len(events)==q['observed_events']
    matched=end==dec;overlap=0
    while end in rem:
        e=rem.pop(end)
        assert e['page_id']==q['page_id'] and e['entity']=='revision' and e['action']=='create'
        assert e['title']==q['jan_title'] and e['ns']==0 and START<=e['ts']<=last and e['ts']<END
        if matched:
            assert e['ts']<='2024-12-03 16:12:45'
            overlap+=1
        end,last=e['parent'],e['ts']
        if end==dec:matched=True
    assert matched and not rem
    return overlap

def run():
    assert __debug__
    d={k:json.loads(checked(R/(k+'.json'),v)) for k,v in PINS.items()}
    base=flat('queue_map29',d['queue_map29']['data_sha256'])
    xm=unique(read('identity_projection29',d['identity_projection29']['identity_projection29.json.gz']))
    e=flat('queue_jan29/evidence',d['queue_jan_evidence29']['details_sha256'])
    stable=flat('stable_identity29',d['stable_identity29']['details_sha256'])
    parent=flat('stable_identity29_parents',d['stable_identity29_parents']['details_sha256'])
    h=d['stable_identity29']['inputs']
    st_roster=read('stable_identity29_rosters',h['private/tail3108/stable_identity29_rosters.json.gz'])['data']
    st_logs=read('stable_identity29_logs',h['private/tail3108/stable_identity29_logs.json.gz'])
    anchor=read('anchor_identity29_gpu04',d['anchor_identity29']['source_sha256'])
    st_events=group(st_roster['events'],'page_id')
    ac_events=group(anchor['events'],'page_id')
    ac_revs=group([r for r in anchor['events'] if r['entity']=='revision' and r['action']=='create'],'rev')
    ac_stubs=unique(anchor['stubs'])
    dec=unique(anchor['dec']);jan=unique(anchor['jan'])
    st_dec=unique(st_roster['dec01']);st_jan=unique(st_roster['jan23'])
    alogs={l['log_id']:l for l in st_logs['rows']}
    matrix=flat('identity_matrix29',d['identity_matrix29']['details_sha256'])
    assert len(base)==3869 and base.keys()==matrix.keys() and stable.keys()==e.keys()==parent.keys()
    by_scope=Counter(screen(x) for x in base.values())
    diagnostic=defaultdict(Counter)
    for k,x in base.items():diagnostic[screen(x)][matrix[k]['classification']]+=1
    primary={k:r for k,r in base.items() if screen(r)=='unique_same_head'}
    assert len(primary)==1664
    assert sum(by_scope.values())==3869
    accepted=set();other=[];monthly=Counter();overlap=Counter();affected_logs=[]
    for k,q in sorted(primary.items()):
        st=k in stable
        y,z=(st_dec[k],st_jan[k]) if st else (dec[k],jan[k])
        stub=e[k]['stub'] if st else ac_stubs[k]
        rev=q['jan_rev']
        assert z['rev']==rev and (z['ns'],z['is_redirect'],z['is_wikitext'])==(0,False,True)
        assert z['title']==q['jan_title'] and z['nbytes']==q['jan_bytes']>0 and y['rev']==q['dec_rev']
        assert stub['page_id']==k and stub['rev']==rev and stub['nbytes']==z['nbytes'] and not stub['redirect']
        if st:
            assert stub['model']=='wikitext' and stub['ns']==0 and stub['title']==z['title']
        else:assert stub['wiki']
        assert all(stub[c]==xm[k][c] for c in ('rev','ts','parent')) and stub['ts']<END
        events=e[k]['events'] if st else ac_revs[rev]
        assert len(events)==1
        event=events[0]
        assert all(event[c]==stub[c] for c in ('rev','ts','parent'))
        detail=dict(page_id=k,rev=rev,dec_ordinary=q['dec_ordinary'],event_page_id=event['page_id'])
        if event['page_id']!=k:
            detail['reason']='different_monthly_owner'
        elif st and parent[k]['child_rows']:
            detail.update(reason='pre_december_children',child_revs=[r['rev'] for r in parent[k]['child_rows']],
                          logs=stable[k]['pre_dec_log_ids'])
        elif not q['dec_ordinary'] or (y['title'],y['ns'])!=(z['title'],z['ns']):
            related=[a for a in anchor['logs'] if a['kind']=='move' and a['dst']==z['title'] and
                     a['associated'] in {r['rev'] for r in ac_events[k]} and a['at_utc']<END]
            detail.update(reason='december_namespace_or_title_differs',logs=[a['log_id'] for a in related])
        elif event['title']!=z['title'] or event['ns']!=0:
            matches=[a for a in alogs.values() if a['kind']=='move' and a['associated']==rev and a['src']==event['title']
                and a['dst']==z['title'] and event['ts']<=a['at']<START]
            detail.update(reason='move_with_revision_log' if matches else 'unexplained_historical_name',
                          logs=[a['log_id'] for a in matches],edit_before_log_start=event['ts']<st_logs['first'])
        else:
            assert y['is_wikitext'] and not y['is_redirect'] and y['nbytes']>0
            assert (y['rev']!=rev or y['nbytes']==z['nbytes'])
            if st:
                assert parent[k]['parent_role']=='same_owner' and not stable[k]['period_log_ids']
                assert not stable[k]['pre_dec_log_ids'] and not stable[k]['period']['own_after_or_tied']
            else:
                logs=[a for a in anchor['logs'] if z['title'] in (a['src'],a['dst']) or a['associated']==rev]
                for a in logs:
                    assert a['kind']=='delete' and a['op']=='revision' and a['at_utc']<stub['ts']
                    affected_logs.append(dict(page_id=k,record=a['log_id'],time=a['at_utc'],head_time=stub['ts'],rev=rev))
            extra=check_path(q,st_events[k] if st else ac_events[k])
            if extra:overlap['pages']+=1;overlap['rows']+=extra
            accepted.add(k)
            continue
        other.append(detail)
    # Only after the structural comparison, check previous list, documentary evidence and missingness.
    reference=flat('identity_heat29',d['identity_heat29']['details_sha256'])
    assert accepted==set(reference) and len(accepted)==1625
    assert len(other)==39 and accepted.isdisjoint(x['page_id'] for x in other)
    assert all(len({base[k][j] for k in accepted})==1625 for j in ('jan_title','jan_rev'))
    a=flat('queue_jan29/checked',d['queue_jan_read29']['details_sha256'])
    b=flat('anchor_restore29/checks',d['anchor_restore29']['details_sha256'])
    assert not a.keys()&b.keys()
    bodies=a|b
    evidence=Counter()
    for k in accepted:
        body=bodies[k]
        assert body['verified'] and body['quality']=='ok' and body['kind']=='no_directive'
        assert all(body[t]==xm[k][t] for t in ('rev','parent','ts')) and body['nbytes']==base[k]['jan_bytes']
        event=e[k]['events'][0] if k in stable else ac_revs[body['rev']][0]
        length=event['nbytes'];value=event['content_hash' if k in stable else 'digest']
        assert (length is None)==(value is None)
        if value is not None:assert length==body['nbytes'] and value==body['digest']
        monthly['missing_fields' if value is None else 'matched_fields']+=1
        evidence[xm[k]['quality']]+=1
    old_holds=sorted(k for k in accepted if base[k]['in_fixed'] or base[k]['identity_check'])
    assert old_holds==sorted(r['page_id'] for r in d['identity_seven29']['rows'])
    assert all(q in stable and e[q]['checks']['digest'] is None and e[q]['checks']['length'] is None for q in old_holds)
    return dict(script=sha(Path(__file__).read_bytes()),inputs=PINS,targets=len(base),scope=by_scope,
        broad_no_annual_requirement=sum(by_scope[t] for t in ('unique_same_head','same_second_revisions','no_annual_head','head_differs')),
        broad_december_ordinary=sum(1 for x in base.values() if x['jan_ordinary'] and x['dec_ordinary'] and not any(x[f] for f in FLAGS)),
        disqualifying_for_quiet_branch=FLAGS,scope_by_existing_review=diagnostic,unique_same_head=len(primary),
        unique_same_head_and_december_ordinary=sum(q['dec_ordinary'] for q in primary.values()),
        corroborated_by_structural_checks=len(accepted),same_as_previous_1625=True,
        same_roster_revision=len(accepted&stable.keys()),dec_to_jan_chain=len(accepted-stable.keys()),
        dec_export_overlap=overlap,jan_body_checked=len(accepted),annual_body_state=evidence,
        monthly_body_fields=monthly,earlier_hold_ids=old_holds,revision_actions_before_target=affected_logs,
        countercases=other,reasons=Counter(r['reason'] for r in other),different_with_december_ordinary=sum(r['dec_ordinary'] for r in other),
        log_lower_bound=st_logs['first'],included_ids_sha256=sha(''.join(str(k)+'\n' for k in sorted(accepted)).encode()),
        sample_drawn=False,draw_allowed=False,integrated=False,membership_changed=False,later_roster_used=False,
        limitations=['Quiet January branch in the 3,869 held rows only. No population change, heat or sample selection.',
                     'Annual metadata only through the cutoff. Missing text or a full payload does not determine identity.',
                     'No post-opening move, subsequent page roster or future revision is used to qualify an ID.',
                     'A historical move can support a separate continuity review. Missing logs may predate coverage.'])
if __name__=='__main__':
    if sys.argv[1:] not in (['--save'],['--check']):raise ValueError('--save or --check')
    doc=run()
    raw=(json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
    if sys.argv[1:]==['--save'] and not OUT.exists():
        with OUT.open('xb') as f:f.write(raw)
    assert OUT.read_bytes()==raw
    print(doc['scope'],doc['reasons'],doc['monthly_body_fields'],sha(raw))
