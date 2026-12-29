"""Reconcile closed receipts. Never draw or persist individual sample IDs."""
from audit_108 import R,get,sha
from fractions import Fraction
from math import isclose
def run(n=132,suffix='Preview'):
    def report(kind):
        tag=kind+str(n)+(suffix if kind in ('lineage','coverage') else '')
        x=get(tag)['report']
        source=kind+'132' if kind=='lineage' and n==132 else kind
        assert x['inputs']['script']==sha(R.parent/('node_'+source+'.py')) and x['sample_drawn'] is False
        return x
    base=get('aligned108')['report']
    refresh,ancestry,activity,lineage,quota=map(report,['refresh','ancestry','activity','lineage','coverage'])
    assert refresh['inputs']['aligned']==base['sha256']
    assert refresh['inputs']['current']==get(f'xml{n}_months18')['opening_sha256']
    assert all(x['inputs']['updated']==refresh['sha256'] for x in (ancestry,activity,lineage,quota))
    assert refresh['rows']==base['rows']-refresh['removed']==sum(refresh['quality'].values())
    assert refresh['hits']==sum(refresh['categories'].values())==refresh['removed']+refresh['categories']['text_checked']
    assert refresh['bodies']['text_checked']==base['bodies']['text_checked']+refresh['categories']['text_checked']
    assert sum(refresh['review'].values())==4994 and sum(ancestry['december_path'].values())==refresh['flags'][0]==173
    assert sum(x[-1] for x in ancestry['xml'])==173 and sum(lineage['owner_checks'].values())==173
    assert lineage['inputs']['ancestry']==ancestry['sha256'] and lineage['dated_sha256']==quota['inputs']['dated']
    assert lineage['still_unknown']==lineage['unknown_before']-lineage['date_checks']['older_exact']
    assert sum(x[1] for x in lineage['dates_by_year'])==lineage['date_checks']['older_exact']
    assert sum(x[1] for x in activity['all30'])+activity['excluded_additions']==activity['eligible']
    for k,row in enumerate(activity['robust30']):
        band=row[0]
        assert row[1:]==[sum(x[i] for x in activity['prior_activity'] if x[0]==band) for i in range(2,8)]
        assert all(a<=b for a,b in zip(row[1:],activity['all30'][k][1:]))
    cells=quota['preview']
    assert sum(x[3] for x in cells)==quota['rows']==refresh['rows']
    assert sum(x[3] for x in cells if x[0]=='unknown')==lineage['still_unknown']
    assert sum(x[4] for x in cells)==quota['checked_unflagged']==refresh['bodies']['text_checked']-refresh['flags'][1]
    target=get('sampling_design')['target']
    shares=[Fraction((target-len(cells))*x[3],quota['rows']) for x in cells]
    seats=[1+int(x) for x in shares]
    for i in sorted(range(len(shares)),key=lambda j:shares[j]%1,reverse=True)[:target-sum(seats)]:seats[i]+=1
    assert seats==[x[-1] for x in cells] and sum(seats)==1000000
    expected=sum(Fraction(x[4]*x[-1],x[3]) for x in cells)
    assert isclose(float(expected),quota['expected_checked_if_uniform'])
    print(n,lineage['source_parts'],refresh['rows'],lineage['still_unknown'],len(cells),sum(seats),round(float(expected),2))
if __name__=='__main__':
    for n in (132,156):
        for suffix in ('Preview',''):
            if (R/f'coverage{n}{suffix}.json').exists():run(n,suffix)
