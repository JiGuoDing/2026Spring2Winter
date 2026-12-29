"""Read small markers and pinned reports only. Does not open a large archive or run SSH."""
from pathlib import Path
from collections import Counter
import gzip,json,hashlib
from datetime import datetime,timezone
D=Path(__file__).resolve().parent
R=D/'results'
HOME=D/'private/tail3108'
def obj(path,signature=None):
    raw=path.read_bytes()
    if signature:assert hashlib.sha256(raw).hexdigest()==signature,path
    return json.loads(raw)
def get(k,sig=None):return obj(R/(k+'.json'),sig)
def signed(label,file=None):
    a=get(label+'_storage')
    assert sorted(a['hosts'])==['gpu04','gpu05']
    if file:
        for h,p in a['hosts'].items():
            m=p['receipt']
            assert m['host']==h
            found=[v for k,v in m['hashes'].items() if k.endswith('/'+file+'.json')]
            assert len(found)==1
            get(file,found[0])
    return a
def main():
    if not __debug__:raise RuntimeError('keep assertions enabled')
    t=get('history_checkpoint_late29_progress')
    label=t['report'];latest=get(label,t['sha256'])
    get(label+'_storage',t['storage_sha256']);signed(label,label)
    assert t['through']==latest['through'] and not latest['draw_allowed']
    assert sum(latest['roles'].values())==6945523 and sum(latest['findings'].values())==431
    proof=HOME/'supplement29'/(label+'.jsonl.gz')
    assert hashlib.sha256(proof.read_bytes()).hexdigest()==latest['ledger_sha256']
    with gzip.open(proof) as f:rows=list(map(json.loads,f))
    assert len(rows)==len({x['previous']['page_id'] for x in rows})==431
    assert Counter(x['finding'] for x in rows)==latest['findings']
    signed('sampling_audit29','missing_feb29')
    f=HOME/'missing_feb29.jsonl.gz'
    assert hashlib.sha256(f.read_bytes()).hexdigest()==get('missing_feb29')['details_sha256']
    with gzip.open(f) as stream:diagnostic={x['page_id']:x for x in map(json.loads,stream)}
    assert len(diagnostic)==141
    cross=Counter()
    for r in rows:
        earlier=r['previous'];later=diagnostic.get(earlier['page_id'])
        if later:
            assert earlier['rev']==later['rev']
            cross[(r['finding'],later['classification'])]+=1
    assert sum(cross.values())==141
    print('UTC',datetime.now(timezone.utc).isoformat(),'local receipts only')
    for task in ['history_source29','history_ship29','history_resolve29']:
        d=get(task+'_progress')
        print(task,json.dumps({k:v for k,v in d.items() if k not in ('proofs','signed_proofs','receipts')},ensure_ascii=False))
    if (R/'history_ahead29_progress.json').exists():
        a=get('history_ahead29_progress');main=get('history_resolve29_progress')['proofs']
        linked={k:r for k,r in a['attempts'].items() if r['state']=='offered'}
        rechecked=linked.keys() & main.keys()
        assert all(main[k]==linked[k]['proof'] for k in rechecked)
        print('read ahead only',a['active'],'offered',len(linked),'primary confirmed',len(rechecked),'errors',a['errors'])
    print('double-checked',label,t['utc'],latest['roles'],latest['findings'])
    print('remaining by heat',latest['remaining_by_heat'],'conditional quotas',latest['conditional_separate_redirects'])
    print('post-opening comparison only',dict(sorted(cross.items())))
    for k in ['identity_matrix29','anchor_restore29','identity_bracket29','identity_changes29','identity_heat29']:
        signed(k,k)
    if (R/'identity_track29_storage.json').exists():
        for k in ('identity_seven29','identity_move29_005','track29_overlap'):signed('identity_track29',k)
    print('outside',get('identity_matrix29')['targets'],get('identity_bracket29')['same_revision_january_body_annual_missing'])
    if (R/'stable_parents29_storage.json').exists():
        signed('stable_parents29','stable_identity29_parents')
        print('parent lookup',get('stable_identity29_parents')['summary'])
    else:print('parent lookup pending confirmation')
    job=get('track_delivery29_progress')
    tag=job['latest'];result=get(tag+'_storage',job['receipts'][tag])
    signed(tag)
    summary=get(tag+'/summary',result['summary_sha256'])
    for host,entry in result['hosts'].items():
        assert entry['receipt']['hashes']['phase2_20261225/workload_'+tag+'/summary.json']==result['summary_sha256']
    counts=summary['counts']['combined']
    assert counts['requests']==result['checks']['total']
    print(tag,{k:counts[k] for k in ['requests','users','distinct_sql','two_steps','sql_calls','outcomes']},result['checks']['reviews'])
    print('no sample drawn, results cumulative, do not add versions')
if __name__=='__main__':main()
