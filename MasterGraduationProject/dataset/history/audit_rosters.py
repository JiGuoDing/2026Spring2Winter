"""Verify the two directory checksums, nested cohort counts and conditional cross-checks."""
from store_coverage import read,wait_file
from base import *
def check():
    records={}
    for d,r in [('jan23',R/'jan23'),('feb01',R)]:
        s=wait_file(r/'roster_verified.json',timeout=7200)
        src=read(r/'roster_source.json')
        assert s['source']==src['sha1'] and s['complete'] and not s['eligible_for_sampling']
        assert s['rows']>s['main']==s['main_nonredirect']+s['redirects']
        assert 0<s['nonempty_wikitext_nonredirect']<=s['main_nonredirect']
        records[d]={k:s[k] for k in ['rows','main','main_nonredirect','redirects','nonempty_wikitext_nonredirect','dump_footer']}
    print(now(),'both source tables checked',records,flush=True)
    j=wait_file(R/'january_bridge.json')
    assert j['observed_main_text']==sum(j['types'].values())==records['jan23']['nonempty_wikitext_nonredirect']
    assert j['source_verified'] and j['pre_cutoff_sources_only'] and not j['sample_drawn']
    f=wait_file(R/'roster_compare_015.json')
    assert f['verified_source'] and not f['sample_drawn']
    assert sum(sum(k.values()) for k in f['cross'].values())==records['feb01']['rows']
    assert sum(f['cross']['text'].values())==records['feb01']['nonempty_wikitext_nonredirect']
    assert f['candidate_absent_from_export']+sum(row['candidate_same_rev']+row['candidate_other_rev'] for row in f['cross'].values())==read(R/'prefix_015.json')['groups']['candidate']
    result=dict(utc=now(),tables=records,jan_bridge=j['types'],feb_comparison=f['cross']['text'],sample_drawn=False,
            cutoff_confirmed_for_all=False)
    js(R/'roster_audit.json',result)
    a=wait_file(R/'active_replay.json')
    assert sum(a['types'].values())==read(R/'active_chains.json')['groups']['one_name_linked']
    u=wait_file(R/'recovered_silent.json')
    assert u['source_verified'] and not u['can_sample']
    assert u['unobserved_in_history']==j['types']['no_event_in_15_months']==u['observed_in_xml']+u['without_xml']
    assert u['observed_in_xml']==sum(u['outcomes'].values())
    result.update(utc=now(),active=a['types'],quiet_crosscheck=u['outcomes'],quiet_no_xml=u['without_xml'])
    js(R/'roster_audit.json',result);print('PASS',result)
if __name__=='__main__':check()
