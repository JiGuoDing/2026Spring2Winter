"""Post-hoc descriptive checks for the gate. No new rollout or model fitting."""
from .collect import *
from sim.online_cluster import extract_online_query_slots as parse

def compare(streams,label):
    groups=defaultdict(Counter)
    cohorts=defaultdict(Counter)
    for s in streams:
        with np.load(source(s)/'query_embeddings_v1.npz') as z:
            vec=dict(zip(z['query_texts'].tolist(),z['embeddings']))
        data={x['req_id']:x for x in requests(s)}
        def trace(m):return readcsv(file((s,'normal','gate',m)).with_suffix('.csv.gz'))
        def key(x):
            return 'miss' if x['kind']=='miss' else 'bad' if x['unsafe']=='1' else 'safe'
        cases={r['query_text']:parse(r['query_text'],r['domain']) for r in data.values()}
        for a,b in zip(trace(G),trace(BASE),strict=True):
            assert a['req_id']==b['req_id']
            r=data[a['req_id']]
            slots=cases[r['query_text']]
            for scope in (s,label):
                group=groups[scope,key(b),key(a)]
                group['n']+=1
                group['target_stale']+=int(a['stale'])
                group['target_semantic']+=a['kind']=='semantic'
                group['target_exact']+=a['kind']=='exact'
                group['ref_stale']+=int(b['stale'])
                if a['source']:
                    src=data[a['source']]
                    group['task_mismatch']+=src['eval_only']['task_id']!=r['eval_only']['task_id']
                    if a['kind']=='semantic':
                        src_text=src['query_text']
                        matched=bool(slots.subject_terms and slots.subject_terms==cases[src_text].subject_terms)
                        group['judge_match']+=matched
                        group['cos_below_097']+=(float(vec[src_text]@vec[r['query_text']])<.97)
                for cohort in ('all','date_read' if slots.dates else 'date_not_read'):
                    c=cohorts[scope,cohort]
                    c['n']+=1
                    for name,x in [('ref',b),('target',a)]:
                        c[name+'_safe']+=key(x)=='safe'
                        c[name+'_bad']+=key(x)=='bad'
                        c[name+'_semantic']+=x['kind']=='semantic'
                        c[name+'_exact']+=x['kind']=='exact'
                        c[name+'_bad_exact']+=(key(x)=='bad' and x['kind']=='exact')
                        c[name+'_bad_semantic']+=(key(x)=='bad' and x['kind']=='semantic')
    table(D/f'{label}_transitions.csv',[dict(scope=s,baseline=k,adaptive=l,**v) for (s,k,l),v in groups.items()])
    table(D/f'{label}_cohorts.csv',[dict(scope=s,cohort=k,**v) for (s,k),v in cohorts.items()])
if __name__=='__main__':
    for label in sys.argv[1:]:
        compare(TEST_STREAMS if label=='original' else NEW,label)
