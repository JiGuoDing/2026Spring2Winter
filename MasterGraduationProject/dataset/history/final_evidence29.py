"""Seal the checked end of this queue and the cross-user measurements. No formal sample."""
from base import D,R,P,sha
from archive_frame29 import bundle
from frame_proposal29 import HOME,DIR,verify_storage,lines
from sample_design import quotas
from jan_ranges import read,encoded,save
from collections import Counter
import sys
def run(write):
    assert __debug__
    def get(name):return read(R/(name+'.json'))
    pins={}
    for name in ['opening_late29_092','frame_proposal29_092','check_union29_092','closing_review29_092',
                 'repeat_growth29','opening_review29','admit_open29']:
        items=[R/(name+'.json')] if name.endswith('092') else [R/({'repeat_growth29':'repeat_gap29',
              'opening_review29':'inside_path29','admit_open29':'admit_open29'}[name]+'.json')]
        pins[name]=verify_storage(name,items)
    stages=['history_source29','history_ship29','history_resolve29','history_ahead29','history_reuse29',
            'history_checkpoint_late29','frame_proposal29','check_union29']
    states={k:get(k+'_progress') for k in stages}
    assert all(x['closed'] and not x.get('errors') and not x.get('error') for x in states.values())
    src,transport,decode,ahead,reuse,*rest=states.values()
    assert all(x['through']==92 for x in rest)
    assert src['verified']==transport['signed']==decode['processed']==92
    assert get('history_resolve29')['results']==decode['proofs']==get('opening_late29_092')['proofs']
    assert all(decode['proofs'][k]==v['proof'] for k,v in ahead['attempts'].items())
    assert sorted(map(int,reuse['offered']))==reuse['confirmed']
    jobs=get('history_source29')['jobs']
    assert src['bytes']==sum(transport['bytes_by_host'].values())==sum(x['bytes'] for x in jobs)
    for h,n in transport['bytes_by_host'].items():
        assert n==sum(x['bytes'] for x in jobs if x['host']==h)
    prop=get('frame_proposal29_092')
    rows=lines(DIR/'frame_proposal29_092.jsonl.gz',prop['details_sha256'])
    roles=Counter(x['proposal'] for x in rows)
    assert len(rows)==len({x['page_id'] for x in rows})==236 and roles==prop['counter']
    for kind,tag in [('missing_body','missing_follow29'),('body_verified_owner_disputed','conflict_body29')]:
        details=lines(HOME/(tag+'.jsonl.gz'),get(tag)['details_sha256'])
        assert {(x['page_id'],x['rev']) for x in rows if x['proposal']==kind}=={(x['page_id'],x['rev']) for x in details}
    moves=get('identity_move29_092')
    assert moves['checkpoint']==sha(R/'opening_late29_092.json')
    assert moves['script']==sha(D/'identity_move29.py')
    by_page={x['page_id']:x for x in moves['rows']}
    changed=[x for x in rows if x['strict']=='snapshot_label_differs']
    assert len(changed)==len(by_page)==9 and moves['movement_check']=={'corroborated_later_move':9}
    for x in changed:
        match=by_page[x['page_id']]
        assert match['rev']==x['rev']
        assert x['proposal']=={'no_directive':'ordinary_version','direct':'redirect_version'}[match['kind']]
    base=get('opening_late29_010')['roles']
    roles_after=dict(ordinary=base['ordinary_evidence']+roles['ordinary_version'],
                     redirects=base['redirect_evidence']+roles['redirect_version'],pending=prop['pending'])
    assert sum(roles_after.values())==6945523
    trial=prop['trial'];cells=trial['rows']
    b={tuple(x['cell']):x['proposed']-x['added'] for x in cells}
    q=quotas(b,1000000)
    assert sum(b.values())==6945523-roles_after['redirects']==trial['conditional_population']-1625
    assert q=={tuple(x['cell']):x['previous_quota'] for x in cells}
    assert trial['seats_reassigned']==sum(max(0,x['trial_quota']-q[tuple(x['cell'])]) for x in cells)
    risk=get('closing_review29_092')['conditional']
    assert risk['assigned_review']+risk['unknown_review']==prop['pending']
    workload=get('grow29_storage')
    assert sha(R/'grow29_storage.json')=='c6807c4250fc3abe376e220ee00b8a840de4b750b0911e50d7c64dcf2bfc122a'
    outcomes=get('stability29_steps_grow29')['results']['literal']['groups']['all/all']
    assert outcomes['requests']==workload['verification']['requests'] and outcomes['executed_steps']==workload['verification']['sql_calls']
    assert get('repeat_gap29')['summaries']['all']['requests']==outcomes['cross_intent']
    files=[R/(k+'_progress.json') for k in stages]+[R/(k+'_storage.json') for k in pins]
    files.extend([D/'identity_move29.py',D/'final_evidence29.py',D/'ADMISSION_AND_SCALE29.md',R/'history_resolve29.json',
                  R/'identity_move29_092.json',R/'grow29_storage.json',D/'history_ahead29.py'])
    inputs={p.name:sha(p) for p in files}
    assert len(inputs)==len(files)
    result=dict(inputs=inputs,through=92,by_host=Counter(x['host'] for x in jobs),
                bytes_by_host=transport['bytes_by_host'],primary_reuse=len(reuse['confirmed']),
                previously_pending=roles,original_frame=roles_after,conditional_without_addition=sum(b.values()),
                proposed_addition=1625,conditional_with_addition=trial['conditional_population'],
                quota_reassigned=trial['seats_reassigned'],unknown_heat_quota=trial['unknown_heat_quota'],
                unassigned_to_assigned_pending_rate_ratio=(risk['unknown_review']/risk['unknown'])/(risk['assigned_review']/risk['assigned']),
                workload=outcomes,users=workload['verification']['users'],integrated=False,
                history_complete=False,queue_complete=True,draw_allowed=False,cache_measured=False,model_execution=False)
    f=R/'final_evidence29.json'
    if write:save(f,encoded(result))
    assert f.read_bytes()==encoded(result)
    files.append(f)
    print(roles_after,roles,sha(f),bundle('final_evidence29',{p.name:p for p in files},write,R/'final_evidence29_storage.json'))
if __name__=='__main__':run(sys.argv[1:]==['--publish'])
