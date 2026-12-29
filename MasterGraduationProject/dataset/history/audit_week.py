"""Read only exported evidence; confirm the weekly snapshot and derived coverage totals."""
from base import *
def audit():
    v=json.loads((R/'week_verified.json').read_bytes())
    w=json.loads((R/'week_windows.json').read_bytes())
    historical=json.loads((R/'latest_progress.json').read_bytes())
    quiet=json.loads((R/'quiet_coverage.json').read_bytes())
    prior=next(m for m in historical['observations'] if m['month']=='2024-11')
    assert prior['added_ids']==quiet['added_ids']
    assert prior['classification']['observed_main']==quiet['added_main_candidates']==quiet['source_matches']
    assert quiet['source_matches']>=quiet['without_events_through_day']>=quiet['screened_ids']>=quiet['page_id_matches']>=quiet['title_and_id_matches']>=quiet['all_titles_match_ids']>0
    assert quiet['id_visits']>=quiet['exact_visits']>=quiet['all_titles_match_visits']>0
    assert w['fixed_still_valid'] and not w['rolling_still_valid']
    aggregate={r['day']:r for r in rows(R/'joint_days.csv')}
    parts={r['input']:r for r in rows(R/'week_parts.csv')}
    idx={r['day']:r for r in rows(R/'traffic_keys.csv')}
    assert v['view_days']==len(w['observed'])==7 and len(parts)==20
    assert quiet['traffic_hash']==aggregate[quiet['day']]['traffic_hash']
    days=[]
    for i,item in enumerate(w['observed']):
        day=(date(2025,2,17)+timedelta(days=i)).isoformat()
        assert item[0]==day
        key=day.replace('-','')
        a=aggregate[day]
        assert item[1:]==[int(a[k]) for k in w['columns'][1:]]
        assert a['sha256']==parts['joint/'+key+'.parquet']['sha256']
        assert a['event_hash']==parts['2026-11.enwiki.'+day[:7]+'.tsv.bz2']['sha256']
        assert a['traffic_hash']==parts['pageviews-'+key+'-user.bz2']['sha256']==idx[key]['input_sha256']
        assert int(a['total_visits'])==sum(int(a[k]) for k in ('shared_visits','no_same_day_revision_visits','no_id_visits'))
        assert int(a['repeated_keys'])==int(idx[key]['repeated_keys'])==0
        days.append(a)
    assert w['independent_feb21']==w['observed'][4][-2:]
    assert v['visits']==sum(int(a['total_visits']) for a in days)
    assert v['view_rows']==sum(int(x['rows']) for x in parts.values() if x['kind']=='pageview')
    print('PASS: weekly source chain, coverage denominators and windows')
if __name__=='__main__':audit()
