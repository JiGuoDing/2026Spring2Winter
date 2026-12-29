"""Ledger linking all 3,869 excluded IDs to one detailed investigation, with no promotion."""
from jan_ranges import sha,digest,read,encoded,save,D,P,R
from archive_frame29 import bundle
from collections import Counter,defaultdict
import json,gzip,sys
HOME=P/'tail3108'
OUT=R/'identity_matrix29.json'
ROWS=HOME/'identity_matrix29.jsonl.gz'
STORAGE=R/'identity_matrix29_storage.json'
QUEUE='8ad244351aa3252ff3bd3615bf84bffa554bba347bf19049a104c511c51ef8e8'
PINS={'absent':'81e3817a851315d340a83075cbadef29880055b3ab13a6a9af12abc64a15b9a9',
      'anchor':'b1f331f4090b9522e0a617ef2e3dbc6e84cbb269d43bd3c2de2c7d4f588a51c9',
      'stable':'a8ced2d4c74d8a92ec8457c6da4c8615179771f9aa11acdc83b0338581a87707',
      'replay':'a8b3dc21d8a00fa38669ab782a92fe410fcbdf6e47e284fb47f857ce5fc9b46e',
      'ties':'dd701ee3a1ff7f69f198a3c37be8fbc1fa034c936494f7a04bf493e0ca4a5b2c'}
GROUPS={'absent':{'missing_january_roster'},'anchor':{'january_not_regular','different_or_absent_december'},
        'stable':{'stable_rosters_no_opening','stable_rosters_different_opening','stable_and_matching_needs_prior_review'},
        'replay':{'requires_event_replay'},'ties':{'tied','candidate_collision'}}
def load(f,h):
    assert sha(f)==h
    with gzip.open(f,'rb') as src:return list(map(json.loads,src))
def join(base,datasets):
    known={r['page_id']:r for r in base}
    assert len(base)==len(known) and set(datasets)==set(GROUPS)
    result={}
    for tag,(data,key) in datasets.items():
        for row in data:
            p=row['page_id'];ref=known[p]
            assert p not in result and ref['next_check'] in GROUPS[tag]
            assert row.get('in_fixed',ref['in_fixed'])==ref['in_fixed']
            if 'jan_rev' in row:assert row['jan_rev']==ref['jan_rev']
            if tag=='stable':assert row['rev']==ref['jan_rev']
            result[p]=dict(page_id=p,prior=ref['next_check'],report=tag+'_identity29',classification=row[key],
                           jan_rev=ref['jan_rev'],in_fixed=ref['in_fixed'],opening_rev=ref['opening_rev'])
    assert result.keys()==known.keys()
    return [result[k] for k in sorted(known)]
def produce(publish):
    assert __debug__ and sha(R/'queue_map29.json')==QUEUE
    base=load(HOME/'queue_map29.jsonl.gz',read(R/'queue_map29.json')['data_sha256'])
    datasets={};files=[D/'identity_matrix29.py',D/'test_identity_matrix29.py',D/'identity_projection29.py',
         R/'identity_projection29.json',HOME/'identity_projection29.json.gz',R/'queue_map29.json',HOME/'queue_map29.jsonl.gz']
    assert sha(files[4])==read(files[3])[files[4].name]
    for tag,h in PINS.items():
        name=tag+'_identity29'
        doc=R/(name+'.json')
        assert sha(doc)==h
        proof=read(doc)
        assert not proof['draw_allowed'] and not proof['eligibility_changed'] and not proof['integrated']
        files.extend([doc,D/(name+'.py'),D/('test_'+name+'.py')])
        if tag=='ties':
            datasets[tag]=(proof['ties']+[proof['collision']],'assessment')
            files.append(HOME/'ties_identity29_sources.json.gz')
            assert sha(files[-1])==proof['source_sha256']
        elif tag=='replay':
            f=HOME/'replay_identity29_events.json.gz'
            assert sha(f)==proof['details_sha256']
            datasets[tag]=(json.loads(gzip.decompress(f.read_bytes()))['rows'],'xml_check');files.append(f)
        else:
            f=HOME/(name+'.jsonl.gz')
            datasets[tag]=(load(f,proof['details_sha256']),dict(absent='evidence_group',stable='evidence',anchor='review')[tag])
            files.append(f)
    files.extend(HOME/f for f in ['absent_identity29_sources.json.gz','absent_identity29_projection.json.gz',
       'anchor_identity29_gpu04.json.gz','anchor_identity29_jan.jsonl.gz','stable_identity29_logs.json.gz','stable_identity29_rosters.json.gz'])
    result=join(base,datasets)
    count=Counter(r['report'] for r in result);fixed=Counter(r['report'] for r in result if r['in_fixed'])
    assert len(result)==3869 and sum(fixed.values())==1794
    flags=defaultdict(Counter)
    for r in result:flags[r['prior']][r['classification']]+=1
    payload=gzip.compress(b''.join(encoded(r) for r in result),mtime=0)
    report=dict(inputs=PINS,source=QUEUE,targets=len(result),fixed=fixed,totals=count,by_original_reason=flags,
        details_sha256=digest(payload),script=sha(D/'identity_matrix29.py'),outside_candidates=True,
        integrated=False,draw_allowed=False,membership_changed=False,
        limits='A diagnostic for every queue ID, not an eligibility decision. Evidence tests vary with the prior issue. The 1794 fixed IDs are a subset.')
    if publish:save(ROWS,payload);save(OUT,encoded(report))
    assert ROWS.read_bytes()==payload and OUT.read_bytes()==encoded(report)
    print(count,fixed,sha(OUT),flush=True)
    files.extend([OUT,ROWS])
    paths={p.name:p for p in files};assert len(paths)==len(files)
    print(bundle('identity_matrix29',paths,publish,STORAGE))
if __name__=='__main__':produce(sys.argv[1:]==['--publish'])
