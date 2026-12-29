"""Offline consistency checks. For database verification use the signed-off GPU host manifests."""
from pathlib import Path
import json,csv,hashlib
here=Path(__file__).resolve().parent
root=here.parent
def read(tag):
    return json.loads((root/'results'/(tag+'.json')).read_bytes())['report']
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def verify():
    src=read('bizsource420')
    result=read('bizcheck420')
    profile=read('bizprofile420')
    targets={q.stem:sha(q.read_text(encoding='utf8')) for q in sorted(here.glob('*.sql'))}
    assert targets==result['query_sha256']==profile['inputs']['query_hash']
    assert len(targets)==11 and result['ordered_checks']==22 and result['staged_checks']==2
    assert result['inputs']['facts']==profile['inputs']['facts']==src['tables']
    for kind in ['bizsource','bizcheck','bizprofile','globalparents','ownercross','daymatch','bizmore','bizpairs']:
        assert hashlib.sha256((root/('node_'+kind+'.py')).read_bytes()).hexdigest()==read(kind+'420')['inputs']['script']
    for case,path in zip(result['cases'],profile['paths'],strict=True):
        assert set(case['outputs'])==set(targets)
        assert case['pre_filter']==[v[0] for v in path['matches']]
        assert case['post_filter']==[v[0] for v in path['matches'] if v[1]<=path['k']]
        assert case['complete_days']==path['denominator']
        assert sum(case['bands'].values())==src['tables']['pages']['rows']
        assert sum(case['outcomes'].values())==len(case['ranked_ids'])==case['outputs']['growth_top']['rows']
    assert sum(v[1] for v in profile['coverage'])==src['tables']['pages']['rows']
    assert sum(v[4] for v in profile['coverage'])==result['cases'][0]['bands']['unknown']
    sources=here.parents[2]/'design/research/public_data_audit_20261224'
    with (sources/'sql_audit.csv').open(encoding='utf-8-sig') as f:
        evidence={v['query']:v for v in csv.DictReader(f)}
    for i in ('71505','69189','65978','77945','66461','111219','81913','77339','53880'):
        source=json.loads((sources/'raw'/('qquery_'+i+'_meta')).read_bytes())['latest_rev']
        assert sha(source['sql'].strip())==evidence[i]['sql_sha256'] and str(source['id'])==evidence[i]['rev']
    grid=read('daymatch420')
    assert sum(grid['states'].values())==src['tables']['pages']['rows']*len(grid['days'])
    assert grid['states']['direct_positive']+grid['verified_zero']==src['tables']['traffic']['rows']
    assert all(d[-1]==0 for d in grid['days'].values()) and not grid['missing_filled']
    more,versions=read('bizmore420'),read('bizpairs420')
    assert more['inputs']['grid']==grid['sha256'] and versions['inputs']['size']==more['sha256']
    assert more['inputs']['facts']==src['tables'] and more['frame_delta']==[0]*4
    for folder,hashes in [('extended',more['sql']),('versions',versions['query_hashes'])]:
        assert hashes=={f.stem:sha(f.read_text(encoding='utf8')) for f in (here/folder).glob('*.sql')}
    for old,new,history in zip(result['cases'],more['cases'],versions['cases'],strict=True):
        assert new['parameters']==old['parameters'] and new['same_leaders']
        assert set(new['outputs'])==set(more['sql'])
        assert old['edits']==new['known_pairs']+new['missing_pairs']==history['edits']==sum(history['coverage'].values())
        for tag in versions['query_hashes']:
            v=history[tag]
            assert v['up']+v['down']+v['equal']==v['paired']<=history['coverage']['paired']
    lookup=json.loads((root/'results/child_lookup444.json').read_bytes())
    assert lookup['pairs']==versions['sha256'] and sum(v['checked'] for v in lookup['hosts'].values())==446
    assert hashlib.sha256((root/'results/catalog_xml444_months18.json').read_bytes()).hexdigest()==lookup['catalog_sha256']
    assert read('ownercross420')['counts'][:3]==[14,14,14]
    rolling=read('windowcalc564')
    audit=read('windowaudit564')
    fresh={p.stem:sha(p.read_text(encoding='utf8')) for p in (here/'rolling').glob('*.sql')}
    earlier=set(targets)|set(more['sql'])|set(versions['query_hashes'])
    assert len(earlier)==25 and len(fresh)==8 and earlier.isdisjoint(fresh)
    assert fresh==rolling['inputs']['sql'] and rolling['ledger']==audit['inputs']['ledger']
    assert rolling['checks']==len(fresh)*2*28 and audit['staged']==112
    for kind in ['windowcalc','windowaudit','queuehistory','queueaudit','tipaudit']:
        assert hashlib.sha256((root/('node_'+kind+'.py')).read_bytes()).hexdigest()==read(kind+'564')['inputs']['script']
    relations,stages=read('relations588'),read('relationaudit588')
    graph={p.stem:sha(p.read_text(encoding='utf8')) for p in (here/'relations').glob('*.sql')}
    assert graph==relations['inputs']['sql'] and len(set(graph)|earlier|set(fresh))==41
    assert relations['cases']==stages['inputs']['relation_rows']
    assert relations['matched']==16 and stages['staged']==6
    for kind in ['lifecross','logowners','relations','relationaudit']:
        assert hashlib.sha256((root/('node_'+kind+'.py')).read_bytes()).hexdigest()==read(kind+'588')['inputs']['script']
    audience=read('audience612')
    query_text={p.stem:p.read_text(encoding='utf8') for p in sorted((here/'audience').glob('*.sql'))}
    assert len(query_text)==8 and len(set(query_text)|set(graph)|earlier|set(fresh))==49
    assert audience['inputs']['sql']=={k:sha(v) for k,v in query_text.items()}
    helper='queries='+repr(query_text)+'\n'+(here/'audience/reference.py').read_text(encoding='utf8')
    assert audience['inputs']['helper_sha256']==sha(helper)
    assert hashlib.sha256((root/'node_audience.py').read_bytes()).hexdigest()==audience['inputs']['script']
    assert audience['inputs']['facts']==src['tables'] and audience['scope']==src['tables']['pages']['rows']
    opening=json.loads((root/'results/review_status612.json').read_bytes())
    assert audience['inputs']['snapshot_frame']==opening['combined_sha256']
    assert audience['inputs']['cases']==[v['parameters'] for v in result['cases']]
    assert audience['inputs']['leaders']==[v['ranked_ids'] for v in result['cases']]
    assert not any(audience[key] for key in ['draw_allowed','production','requests_generated','sample_drawn'])
    assert audience['matched']==audience['staged']==len(query_text)*len(result['cases'])
    for case,old in zip(audience['cases'],result['cases'],strict=True):
        assert case['complete']['rows']==old['complete_days']
        assert case['leaders']==old['outputs']['growth_top']
        assert set(case['outputs'])==set(query_text)
        for key in ['half_reach','sensitivity']:
            rows=case[key]
            summary=json.dumps(rows,ensure_ascii=False,separators=(',',':'))
            assert case['outputs']['leader_sensitivity' if key=='sensitivity' else key]==dict(rows=len(rows),sha256=sha(summary))
        assert all(0<=retained<=size==case['leaders']['rows'] for _,size,retained in case['sensitivity'])
        assert 0<=case['share_overlap']<=min(case['leaders']['rows'],case['outputs']['share_gains']['rows'])
    if __package__:
        from .revisions import check as revision_check
    else:
        from revisions import check as revision_check
    args,_=revision_check.job()
    revision_check.verify(read('revision_business420'),args)
    wiki_queries=set(args['queries'])|set(query_text)|set(graph)|earlier|set(fresh)
    assert len(wiki_queries)==57
    if __package__:
        from .filings import check as filing_check
    else:
        from filings import check as filing_check
    args,filing_queries,source,_=filing_check.inputs()
    verified=read('filing_business_v1')
    filing_check.verify(verified,args,source)
    assert len(wiki_queries|set(filing_queries))==65
    assert source['verified_sha256']==40 and source['known']+source['unknown']==160
    assert len({r['day'] for r in verified['daily']})==35
    print('OK: 9 public query revisions, 40 filings, 65 SQL files, 546 + 296 comparisons, 136 staged checks, 24 denied SQL checks')
if __name__=='__main__':verify()
