"""Page-level review ledger and counterfactual quotas only. No sample or assignments."""
import gzip,json,sys
from collections import Counter
from base import D,P,R,sha
from jan_ranges import save,read,digest,encoded
from sample_design import quotas
from sampling_ready29 import key_from_columns
H=P/'tail3108'
OLD='frame_proposal29_092'
OUT=R/'frame_bridge30.json'
DETAIL=H/'frame_bridge30.jsonl.gz'
N=1_000_000

def owner_pre(pre):
    if pre['separation']!='quiet_two_heads':return 'hold_activity'
    assert pre['same_head'] and pre['jan_stub_exact'] and not pre['roster_conflict']
    assert not any(pre[k] for k in ('activity','issues','direct_children','log_ids'))
    if pre['alternate_dec']==pre['alternate_jan']=='absent' and not pre['alternate_stub']:
        return 'absent_in_both'
    if (pre['alternate_dec']==pre['alternate_jan']=='redirect' and pre['alternate_stub_older']
        and pre['alternate_stub'] and pre['alternate_same_as_own_january_head']):
        return 'older_redirect'
    return 'hold_other_alternate'

def role_diag(row,listed):
    # No caller may use the February metadata as a pre-opening predicate.
    role=row['role']
    assert not row['body_verified'] and not row['approved_for_sampling']
    if role is None:
        return 'identity_only' if row['january']['identity_support'] else 'identity_open'
    f=row['february']
    assert row['january']['identity_support'] and not f['barriers'] and f['later_role_evidence']==role
    assert f['name_owners']==f['revision_owners']==[row['page_id']] and len(f['page'])==1
    p=f['page'][0]
    assert p['page_id']==row['page_id'] and p['rev']==row['rev'] and p['ns']==0
    assert role in ('redirect','ordinary') and p['is_redirect']==listed==(role=='redirect')
    return 'later_'+role

def trial(base,changes):
    assert not set(changes)-set(base)
    cells={k:n+changes.get(k,0) for k,n in base.items()}
    original=quotas(base,N); q=quotas(cells,N)
    assert len(cells)==75 and sum(q.values())==N
    def unknown(c):return sum(v for k,v in c.items() if k[2]==-1)
    return dict(population=sum(cells.values()),unknown_heat=unknown(cells),quota=sum(q.values()),
        unknown_heat_quota=unknown(q),seats_moved=sum(max(q[k]-original[k],0) for k in q),
        cells_changed=sum(q[k]!=original[k] for k in q),
        cells=[dict(cell=k,population=cells[k],quota=q[k],delta=q[k]-original[k]) for k in sorted(cells)])

def make(write=False):
    assert __debug__ and sha(R/(OLD+'.json'))=='b69a0147e0dc067f11ad4ef4f60a897f32cc9574fc9bf18a6552b586c42736dc'
    parents={}
    def table(n,rel='',field='details_sha256'):
        report=R/(n+'.json');parents[n]=sha(report)
        f=H/((rel or n)+'.jsonl.gz')
        assert sha(f)==read(report)[field],n
        rows=list(map(json.loads,gzip.open(f)))
        if n=='name_path30':
            for row in rows:
                for k in ('page_id','rev'):row[k]=row['evidence'][k]
        result={r['page_id']:r for r in rows}
        assert len(result)==len(rows)
        return result
    f=table(OLD,'supplement29/'+OLD)
    active={p:r for p,r in f.items() if r['proposal'] in ('missing_body','body_verified_owner_disputed')}
    body=table('role_bridge30');vis=table('visibility30','public_recheck30/visibility30')
    red=table('redirect_table30','public_recheck30/redirect_table30');ext=table('exception30')
    own=table('owner_bridge30');add=table('outside_owner30')
    old_add=table('admit_open29','admit_open29_additions','addition_sha256')
    inside=table('inside_review29');names=table('name_path30');paths=table('inside_path29')
    orig=table('opening_roles29')
    assert set(body)==set(vis)=={p for p,r in active.items() if r['proposal']=='missing_body'}
    assert set(ext)-set(body)=={79036963}  # concurrent draft, a witness only
    assert set(ext)&set(body)=={p for p,r in body.items() if not r['january']['identity_support']}
    assert all(ext[p]['pre_opening']['head']==body[p]['rev'] for p in set(ext)&set(body))
    assert set(active)-set(body)=={p for p,r in own.items() if r['group']=='pending28'}
    assert set(inside)-set(names)-set(paths)=={p for p,r in own.items() if r['group']=='inside144'}
    assert set(inside)==set(names)|set(paths)|{p for p in own if own[p]['group']=='inside144'}
    assert len(active)==160 and len(inside)==265 and len(names)+len(paths)==121
    assert len(set(active)|set(inside)|set(add)|set(old_add))==160+265+5+1625
    assert len({r['rev'] for r in (active|inside|add|old_add).values()})==160+265+5+1625
    assert set(add)=={p for p,r in own.items() if r['group']=='outside32' and not owner_pre(r['pre']).startswith('hold')}
    assert {p for p in body if red[p]['redirect_record'] and not body[p]['role']}=={79035234}
    for p,r in (active|inside).items():
        assert orig[p]['rev']==r['rev']
        for ref in (body,vis,own,names,paths):
            if p in ref:assert ref[p]['rev']==r['rev']
    rows=[]
    for p,r in sorted((active|inside|add).items()):
        group='target' if p in active else 'existing' if p in inside else 'outside'
        if p in add:
            cell=tuple(r['cell']);assert r['rev']==own[p]['rev'] and not r['eligible']
        else:
            x=orig[p];cell=key_from_columns(x['recency'],x['size_bin'],None if x['heat']==-1 else x['heat'])
            if p in active:assert cell==tuple(r['cell'])
            else:assert r['january_body']=='text_checked'
        if p in own:
            pre=owner_pre(own[p]['pre']);diag='owner_dispute'
        elif p in names:
            pre=names[p]['decision'];diag='name_review'
        elif p in paths:
            pre=paths[p]['path_status'];assert pre=='consistent_in_two_months'
            diag='event_payload_missing'
        else:
            assert p in body and red[p]['group']=='missing_body' and vis[p]['public_result']=='badrevids'
            pre='hold_missing_body'
            diag=role_diag(body[p],red[p]['redirect_record'] is not None)
        rows.append(dict(page_id=p,rev=r['rev'],group=group,cell=cell,pre=pre,
            diagnostic=diag,unresolved=pre.startswith('hold'),selection_changed=False))
    ref=read(R/(OLD+'.json'))['trial']['rows']
    base={tuple(r['cell']):r['proposed'] for r in ref}
    assert sum(base.values())==6946662 and quotas(base,N)=={tuple(r['cell']):r['trial_quota'] for r in ref}
    def counts(pred):return Counter(r['cell'] for r in rows if pred(r))
    old=counts(lambda r:r['group']!='outside')
    assert all(old[tuple(r['cell'])]==r['prior_or_active_review'] for r in ref)
    def change(include_outside,hold):
        delta=Counter()
        for r in rows:
            if r['group']=='outside':
                if include_outside:delta[r['cell']]+=1
            elif hold(r):delta[r['cell']]-=1
        return trial(base,delta)
    cases=dict(reference=trial(base,{}),plus_five=change(True,lambda r:False),
        no_text_132=change(False,lambda r:r['pre']=='hold_missing_body'),
        pre_only_conditional=change(True,lambda r:r['unresolved']),
        retrospective_only=change(True,lambda r:r['diagnostic']=='later_redirect'))
    summary={}
    for r in rows:
        for label in (r['group'],r['group']+'/diagnostic/'+r['diagnostic'],r['group']+'/pre/'+r['pre']):
            s=summary.setdefault(label,Counter(n=0,unknown_heat=0,unresolved=0))
            s.update(n=1,unknown_heat=int(r['cell'][2]==-1),unresolved=int(r['unresolved']))
    assert summary['target']['unknown_heat']==96 and summary['existing']['unresolved']==15
    assert summary['target']['unresolved']==132 and not summary['outside']['unresolved']
    assert cases['pre_only_conditional']['population']==6946662+5-132-15
    raw=gzip.compress(b''.join(map(encoded,rows)),mtime=0)
    out=dict(parents=parents,script=sha(D/'frame_bridge30.py'),details_sha256=digest(raw),
        reviewed=len(rows),summary=summary,scenarios=cases,unreviewed_outside_this_ledger=2244-5,
        draw_allowed=False,membership_changed=False,sample_drawn=False,integrated=False,
        limits=['A ledger of specific exceptions with the previous 1625 additions assumed, not an audit of every member.',
                'Pre-only conditional keeps owner and title candidates under stated evidence rules. It is not a proof of a complete lifetime or a public-use grant.',
                'Only retrospective_only uses a post-opening observation. No scenario creates a roster, alters eligibility, substitutes pages or selects a sample.',
                'Read pre and diagnostic separately. Missing public text is not evidence that a page did not exist.'])
    if write:save(DETAIL,raw);save(OUT,encoded(out))
    assert DETAIL.read_bytes()==raw and OUT.read_bytes()==encoded(out)
    print(sha(OUT),summary['target'],summary['existing'])
    for k,v in cases.items():print(k,{c:n for c,n in v.items() if c!='cells'})
if __name__=='__main__':make(sys.argv[1:]==['--save'])
