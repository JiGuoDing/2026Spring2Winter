"""Offline first-release consistency check, independent of private paths. Not a re-run of SQL."""
from base import *
def audit():
    assert __debug__
    v=json.loads((R/'first_verified.json').read_bytes())
    pairs=json.loads((R/'first_pairs.json').read_bytes())
    parts=rows(R/'first_parts.csv')
    finance=rows(R/'financial_load.csv')
    hints=rows(R/'first_notifications.csv')
    cal=rows(T/'results/calendar.csv')
    assert len(cal)==v['days']==97
    assert sum(int(x['revision_rows']) for x in cal)==v['revisions']
    assert sum(int(x['revision_rows'])+int(x['page_rows']) for x in cal)==v['event_rows']
    assert sum(int(x['revision_rows']) for x in cal if x['day_utc']>='2025-02-01')==v['window_revisions']
    assert len(finance)==v['filings']==40
    assert sum(int(x['total']) for x in finance)==sum(v['fact_status'].values())==v['facts']
    assert len(rows(T/'results/questions.csv'))==v['questions']
    for x in finance:
        assert int(x['total'])==sum(int(x[k]) for k in ['plain','dimensional','pending'])
    assert sum(int(x['plain']) for x in finance)==v['fact_status']['parsed']
    sources={x['file']:x for x in inventory()}
    assert len({x['input'] for x in parts})==len(parts)
    for p in parts:
        r=sources[p['input']]
        h=r.get('official_sha256') or r.get('local_sha256')
        if h:assert h==p['sha256']
        if p['kind']=='pageview':
            assert p['ready']==next(x['view_assumed_release_utc'] for x in cal if x['view_file']==p['input'])
    for k,label in [('wiki_event','event_rows'),('pageview','view_rows')]:
        assert sum(int(p['rows']) for p in parts if p['kind']==k)==v[label]
    assert sum(1 for p in parts if p['kind']=='pageview')==v['view_days']
    for arc in v['archives']:
        n=arc['counts']
        assert n['total']==sum(n[x] for x in ['future','ok','empty','missing','inconsistent'])
        assert sources[arc['source']]['official_sha256']==arc['sha256']
    assert sum(v['relations'].values())==sum(arc['counts']['edges'] for arc in v['archives'])
    assert sum(group['pairs'] for group in pairs['groups'])==pairs['pairs']<=pairs['all_window_verified']<=v['verified_revisions']
    assert all(float(x['committed_to_receive_us'])>=float(x['send_to_receive_us'])>=0 for x in hints)
    assert list(map(int,(x['seq'] for x in hints)))==list(range(1,7))
    for x in rows(R/'earlier_examples.csv'):
        assert int(x['raw_rows'])==sum(int(x[k]) for k in ['other','excluded_timestamp','rows'])
        assert sources[x['input']]['local_sha256']==x['sha256']
    print('PASS: first release exports and source inventory agree')
if __name__=='__main__':audit()
