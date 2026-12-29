"""Read-only arithmetic, identity, evidence and time-boundary checks on the fixed construction outputs."""
from base import *
from population import S
def load(k):return json.loads((R/(k+'.json')).read_bytes())
def run():
    old=load('population_year');fp=load('prefix_015')
    assert sum(fp['groups'].values())==fp['positive_ids']==22725074
    assert fp['retained']+fp['withdrawn']==old['groups']['candidate']
    assert fp['retained']+fp['older_added']==fp['groups']['candidate']
    m=rows(R/'prefix_015_months.csv')
    assert len(m)==15 and sum(int(r['disqualified_since_annual']) for r in m)==fp['withdrawn']
    assert sum(int(r['candidate']) for r in m)==fp['groups']['candidate']
    g=load('gap_015')
    assert sum(g['outcomes'].values())==g['original_ids']==load('coverage_gap')['absent_from_annual']
    assert g['original_ids']==g['found']+g['outcomes']['before_history']+g['outcomes']['absent_inside_history']
    conflict=load('december_exception');raw,=conflict['raw']
    assert str(conflict['expected_page'])!=raw['page'] and str(conflict['expected_rev'])==raw['revision']
    assert raw['time'][:19]==conflict['expected_time'] and (int(raw['parent']),int(raw['nbytes']),raw['digest'])==tuple(conflict['xml'][:3])
    assert not conflict['reassigned']
    evidence=load('xml30_months15');cnt=evidence['counts']
    assert sum(evidence['opening_groups'].values())==evidence['opening_ids']
    assert cnt['total']==sum(cnt[k] for k in ['empty','future','ok','missing','inconsistent'])
    assert len(load('catalog_xml30_months15')['routes'])==32
    preview=load('silent_preview');snapshot=load('silent_check');diff=load('boundary_check')
    assert preview['sha256']==snapshot['locked_sha256']==sha(S/'silent_preview.parquet')
    assert preview['observed_in_xml']+preview['without_xml']==preview['unobserved_in_history']
    assert preview['outcomes']['corroborated']==snapshot['rows']==sum(snapshot['outcomes'].values())
    assert len(diff['page_changes'])==snapshot['outcomes']['revision_change']
    assert all(row['matches_opening_parent'] and row['length_matches'] and row['ts']>='2025-02-01' for row in diff['page_changes'])
    assert not any((preview['source_verified'],preview['can_sample'],snapshot['sampling_allowed'],fp['sample_drawn']))
    assert sum(x[2] for x in load('bridge_events')['types'])==load('bridge_events')['events']
    assert all((D/f).is_file() for f in ['jan_bridge.py','roster_source.py','roster_parse.py'])
    extended=load('xml36_months15')
    cutoffs=load('cutoff_counts')
    assert cutoffs['before_feb01']==sum(extended['opening_groups'].values())==extended['opening_ids']
    assert cutoffs['before_mar08']==extended['counts']['pre_cutoff_pages']
    assert cutoffs['before_mar08']-cutoffs['before_feb01']==len(cutoffs['first_seen_after_opening'])==2
    assert extended['counts']==load('body_receipts')['counts']
    assert len(load('catalog_xml36_months15')['routes'])==38
    activity=load('active_chains')
    assert sum(activity['groups'].values())==load('bridge_events')['positive_ids']
    assert activity['groups']['one_name_linked']==activity['clean_single']+activity['clean_multiple']
    if (R/'sensitivity.json').exists():
        nested=load('sensitivity')
        assert nested['prior']-nested['withdrawn']+nested['added']==nested['current']==load('prefix_018')['groups']['candidate']
        assert nested['previous_gap']==nested['newly_aligned']+nested['remaining']
    if (R/'roster_audit.json').exists():
        summary=load('roster_audit')
        jan=load('january_bridge')
        q=load('quiet_sensitivity')
        assert jan['observed_main_text']==q['roster_text']==sum(summary['jan_bridge'].values())
        assert q['no_event_15']==sum(q['outcomes_18'].values())==summary['jan_bridge']['no_event_in_15_months']
        f=load('roster_compare_015')
        assert sum(sum(row.values()) for row in f['cross'].values())==summary['tables']['feb01']['rows']
        assert summary['tables']['feb01']['nonempty_wikitext_nonredirect']==sum(f['cross']['text'].values())
        assert not f['sample_drawn'] and not summary['cutoff_confirmed_for_all']
        assert q['roster']==jan['roster_pin']==load('jan23/roster_verified')['source']
        assert load('active_replay')['matched']==sum(summary['active'][x] for x in ['revision_in_chain','parent_of_first'])
    if (R/'opening_union.json').exists():
        union=load('opening_union')
        demand=jan['types']['replay_page']
        assert not union['sample_drawn'] and not union['eligible_population']
        assert union['origins']['both']==demand
        assert sum(union['only_activity'].values())==load('bridge_events')['positive_ids']-demand
        assert union['unique_ids']==jan['observed_main_text']+sum(union['only_activity'].values())
        assert [row['bucket'] for row in union['by_jan_bytes']]==[1,2,3]
        assert union['jan_byte_bounds']==load('sampling_design')['bytes']
        for k in union['totals']:assert union['totals'][k]==sum(row[k] for row in union['by_jan_bytes'])
        for row in union['by_jan_bytes']:
            assert row['xml_confirmed_quiet18']<=row['quiet_still_absent18']<=row['quiet15']<=row['jan']
            assert row['quiet_still_absent18']<=row['absent18']<=row['jan']
        print('PASS: pre-cutoff union, conserved source counts, missing pages by size')
    print('PASS: frame, gaps, cross-source ID, 36 archives, UTC boundaries, guard interval, frozen preview')
if __name__=='__main__':run()
