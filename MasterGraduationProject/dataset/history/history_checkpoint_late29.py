"""Freeze cumulative, locally rechecked evidence separately from the sampling frame."""
from history_resolve29 import (refs, inspect, PROGRESS, CODE, FOUND, CHECKS, ROLE,
    PLAN, PIN, DIR, guard, read, checkbytes, encode)
from base import D,P,R,js,sha,now
from archive_frame29 import bundle
from sampling_ready29 import key_from_columns,scenario
from collections import Counter
import gzip,json,sys,time
STATUS=R/'history_checkpoint_late29_progress.json'
MILESTONES=(1,2,3,5,10,20,40,60,80,92)
def key(x):
    return key_from_columns(x['recency'],x['size_bin'],None if x['heat']==-1 else x['heat'])
def reconcile(pending,targets,observed):
    assert len(pending)==431 and len(targets)==403 and targets.keys()<=pending.keys()
    assert observed.keys()<=targets.keys() and 81719834 in targets and 81719834 not in observed
    rows=[]
    for pid,r in sorted(pending.items()):
        assert pid==r['page_id'] and r['role']=='unresolved'
        if pid in targets:
            assert targets[pid]['rev']==r['rev'] and r['body']==targets[pid]['prior']
        else:assert r['body'] in ('hold_revision_conflict','review_mismatch')
        v=observed.get(pid)
        if v:
            assert v['page_id']==pid and v['rev']==r['rev'] and r['body']==v['prior']
            finding=v['finding']
        elif pid not in targets:finding='prior_conflict'
        elif pid==81719834:finding='outside_available_ranges'
        else:finding='awaiting_volume'
        role={'exact_ordinary_body':'ordinary_evidence','exact_redirect':'redirect_evidence'}.get(finding,'unresolved')
        if role!='unresolved':assert v and v['payload_sha256']
        rows.append(dict(previous=r,evidence=v,finding=finding,role=role))
    return rows
def projection(rows,baseline):
    roles=Counter(baseline['roles'])
    roles['unresolved']-=len(rows)
    roles.update(r['role'] for r in rows)
    assert sum(roles.values())==6945523 and min(roles.values())>=0
    extra=Counter(key(x['previous']) for x in rows if x['role']=='redirect_evidence')
    cells={key(x):x for x in baseline['cells']}
    assert len(cells)==75 and extra.keys()<=cells.keys()
    pop={k:x['population']-x['redirect']-extra[k] for k,x in cells.items()}
    quotas,preview=scenario(pop,{k:x['design_preview'] for k,x in cells.items()},1000000)
    assert preview['population']==6945523-roles['redirect_evidence']
    heat=Counter(key(x['previous'])[2] for x in rows if x['role']=='unresolved')
    return dict(roles=roles,remaining_by_heat={str(k):v for k,v in heat.items()},
        findings=Counter(x['finding'] for x in rows),conditional_separate_redirects=preview,
        strata=[dict(key=list(k),population=pop[k],quota=quotas[k]) for k in sorted(pop)])
def checkpoint(n,items,pending,baseline,write):
    assert n in MILESTONES and sha(PLAN)==PIN
    meta=read(PROGRESS);jobs=read(PLAN)['jobs'][:n];observed={};proofs={}
    paths={p.name:p for p in [PLAN,DIR/'dumpstatus.json',CODE,R/'opening_roles29.json',
        D/'history_resolve29.py',D/'history_ship29.py',D/'history_source29.py',D/'redirect_source.py',
        D/'history_checkpoint_late29.py',D/'sampling_ready29.py',D/'test_history_late29.py']}
    code=CODE.read_text(encoding='utf8')
    for i,j in enumerate(jobs,1):
        assert i==j['seq']
        doc,sig=inspect(j,items,False,code)
        assert sig==meta['proofs'][str(i)]
        proofs[str(i)]=sig
        for row in doc['rows']:
            assert row['page_id'] not in observed
            observed[row['page_id']]=row
        for folder,p in [('validation',CHECKS/('%03d.json'%i)),('observations',FOUND/('%03d.json.gz'%i)),
                         ('sources',DIR/('%03d.json'%i)),('transport',P/'logs'/('%s_revision_feb29_%03d.json'%(j['host'],i)))]:
            paths[folder+'/'+p.name]=p
    if n==92:assert items.keys()-observed.keys()=={81719834}
    rows=reconcile(pending,items,observed)
    label='opening_late29_%03d'%n
    ledger=DIR/(label+'.jsonl.gz');report=R/(label+'.json')
    checkbytes(ledger,gzip.compress(b''.join(map(encode,rows)),mtime=0),write)
    doc=dict(through=n,checked=len(observed),opening=ROLE,plan=PIN,proofs=proofs,ledger_sha256=sha(ledger),
        calculation=sha(D/'history_checkpoint_late29.py'),membership_changed=False,draw_allowed=False,
        integrated=False,sample_drawn=False,event_flags_retained=True,**projection(rows,baseline))
    checkbytes(report,encode(doc),write)
    paths.update({p.name:p for p in [ledger,report]})
    storage=R/(label+'_storage.json')
    sig=bundle(label,paths,write,storage)
    return dict(utc=now(),through=n,report=label,sha256=sha(report),storage_sha256=sig,
                closed=n==92,draw_allowed=False,integrated=False)
def run(write):
    assert __debug__ and sha(D/'redirect_source.py')=='a69549aa93ad96caf1679ad26debbbb199cc97bc9037d69fd06677212e8a9901'
    items=refs();baseline=read(R/'opening_roles29.json')
    with gzip.open(DIR.parent/'opening_roles29.jsonl.gz','rb') as f:
        pending={r['page_id']:r for r in map(json.loads,f) if r['role']=='unresolved'}
    last=read(STATUS)['through'] if STATUS.exists() else 0
    if last:
        rec=checkpoint(last,items,pending,baseline,False)
        old=read(STATUS)
        assert dict(rec,utc=old['utc'])==old
    if not write:
        assert last
        return
    start=time.monotonic()
    while last<92:
        state=read(PROGRESS)
        prefix=next((i-1 for i in range(1,93) if str(i) not in state['proofs']),92)
        eligible=[n for n in MILESTONES if last<n<=prefix]
        if eligible:
            rec=checkpoint(max(eligible),items,pending,baseline,True)
            js(STATUS,rec);last=rec['through'];print(rec,flush=True)
        elif state['errors'] or time.monotonic()-start>86400:raise RuntimeError('inspect decoder progress')
        else:time.sleep(20)
if __name__=='__main__':
    if sys.argv[1:] not in (['--follow'],['--verify']):raise ValueError('choose --follow or --verify')
    with guard('checkpoint'):run(sys.argv[1:]==['--follow'])
