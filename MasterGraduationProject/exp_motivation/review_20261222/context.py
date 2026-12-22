"""Post-hoc descriptions only. No changes to the pre-specified main sample."""
from .common import *
from sim.online_cluster import extract_online_query_slots as parse
from statistics import fmean
def context():
    r=readcsv(R/'m2_baselines_5seeds.csv')
    a=[]
    for y in readcsv(R/'m2_summary_5seeds.csv'):
        if y['capacity']!='50':continue
        sub=[x for x in r if all(x[k]==y[k] for k in ('capacity','policy','view','ttl_hours'))]
        assert len(sub)==5
        valid=fmean(100*int(x['safe'])/int(x['n']) for x in sub)
        err=fmean(100*int(x['unsafe'])/int(x['hits']) for x in sub)
        assert abs(valid-float(y['valid_reuse_all_pct_mean']))<.011 and abs(err-float(y['unsafe_among_hits_pct_mean']))<.011
        a.append(dict(view=y['view'],method=y['policy'],valid_pct=round(valid,4),error_pct=round(err,4)))
    req={x['req_id']:x for x in requests(S)}
    rows=readcsv(D/'risk_detail.csv')
    def hard(i):
        return parse(req[i]['query_text'],req[i]['domain']).hard_param_key()
    counts=defaultdict(Counter)
    for x in rows:
        hard_match=hard(x['source'])==hard(x['req']) and float(x['cosine'])>=.92
        for name,included in [('all',True),('hard_and_092',hard_match)]:
            if not included:continue
            c=counts[name,x['subject']]
            c['n']+=1
            c['good']+=1-int(x['unsafe'])
            c['bad']+=int(x['unsafe'])
            c['mismatch']+=int(x['mismatch'])
            c['stale']+=int(x['stale'])
            if int(x['visible_ok']):
                c['good_after_version']+=1-int(x['unsafe'])
                c['bad_after_version']+=int(x['unsafe'])
    table(D/'ttl.csv',a)
    table(D/'subject.csv',[dict(subset=k,subject=q,**v) for (k,q),v in counts.items()])
    misc=dict(unknown_rejected_good=sum(x['subject']=='unknown' and x['unsafe']=='0' for x in rows),
        visible_to_instant_block=sum(x['visible']=='1' and x['instant']=='0' for x in rows),
        instant_only=sum(x['visible']=='0' and x['instant']=='1' for x in rows),
        delay_only=sum(int(x['delay_only']) for x in rows),
        distinct_delay_events=len({x['delay_ids'] for x in rows if int(x['attributable'])}),
        unique_related_requests=len({r['req'] for r in readcsv(D/'pairs.csv')}))
    dump(D/'scope.json',misc)
if __name__=='__main__':context()
