"""Offline invariants for the frozen page lifecycle and accumulating traffic records."""
from base import *
from opening_life import examples
def get(k):return json.loads((R/(k+'.json')).read_bytes())
def audit():
    examples()
    record=get('openingHistory01')['report']
    u=get('opening_union')
    proof=get('opening_postcheck')
    active=get('bridge_events')
    assert record['source_code']==sha(D/'node_opening.py') and record['resolver']==sha(D/'opening_life.py')
    assert record['roster']==get('jan23/roster_verified')['source']
    assert record['rows']==sum(record['status'].values())==sum(record['outcomes'].values())==u['unique_ids']
    assert record['active']==sum(x[2] for x in record['lifecycle'])==active['positive_ids']==sum(record['roots'].values())
    assert record['events']==active['events'] and record['status']['static']==u['origins']['only_jan_text']
    assert record['status']['review']==sum(record['unresolved'].values())
    assert record['sha256']==proof['source'] and proof['diagnostic_only'] and not record['sample_drawn']
    assert record['outcomes']=={k:sum(v.values()) for k,v in proof['table'].items()}
    candidates=record['outcomes']['stable_main']+record['outcomes']['replayed_main']
    routes=get('opening_archive_coverage')
    assert routes['routed']+routes['unrouted']==candidates==routes['pages']
    parts=rows(R/'opening_archive_routes.csv')
    assert sum(int(x['source_bytes']) for x in parts if int(x['preliminary_main_ids']))==routes['required_bytes']
    exc=get('historical_exception')
    assert [exc['page_id']]==routes['missing_examples'] and not exc['full_history']
    assert exc['body_sha256']==sha(P/'historical_exception/opening.wiki')
    for n in (60,84):
        if not (R/f'bodyMatch{n}.json').exists():continue
        check=get(f'bodyMatch{n}')['report'];xml=get(f'xml{n}_months18')
        assert record['sha256']==check['opening_source'] and check['xml_source']==xml['opening_sha256']
        assert sum(check['counts'].values())==xml['opening_ids']==sum(sum(v.values()) for v in check['detail'].values())
        assert check['counts']['text_checked']==sum(x.get('text_checked',0) for x in check['detail'].values())
        assert not check['sample_drawn'] and not check['full_history_verified']
    stages=get('prior_storage')['days'];old=get('priorHistory01');new=get('idViews01')
    for k,x in old['days'].items():
        assert x['page_sha256']==record['sha256'] and '20241202'<=k<='20250130'
        assert sum(v[0] for v in x['categories'].values())==x['rows']
        assert sum(v[1] for v in x['categories'].values())==x['visits']
        if k in stages:assert x['source']==stages[k]['source'] and x['visits']==stages[k]['visits']
    for k in set(new['days']) & set(old['days']):
        x=new['days'][k];y=old['days'][k]
        assert x['page_sha256']==record['sha256'] and x['source']==y['source']
        assert x['reported_id']==x['exact_title']+x['different_title']
        assert x['exact_title']==y['categories']['linked'][1] and x['different_title']==y['categories']['name_mismatch'][1]
    audit=get('traffic_name_audit')
    assert audit['mismatch_visits']==sum(r[3] for r in audit['values'])==old['days']['20241202']['categories']['name_mismatch'][1]
    if old['summary'] and new['summary']:
        assert old['summary']['days']==new['summary']['days']==len(stages)==60
        assert old['summary']['linked']==new['summary']['exact_title']
    print('PASS: frozen replay, diagnostic export, archive map, body and available day receipts',len(stages),old['verified'],new['verified'])
if __name__=='__main__':audit()
