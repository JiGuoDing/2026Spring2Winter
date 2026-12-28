"""Read-only audit of the disabled gate, saved summaries and report inputs."""
import csv
import gzip
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path
from functools import lru_cache
import numpy as np
from sim.online_cluster import extract_online_query_slots
from sim.rekey.base import source
from .run import HERE, CHAPTER, JOBS


@lru_cache(None)
def terms(text, domain):
    return extract_online_query_slots(text,domain).subject_terms


def audit(root):
    for line in (root/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        sha,name=line.split('  ',1)
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==sha,name
    protocol=json.loads((root/'protocol.json').read_text())
    assert hashlib.sha256(CHAPTER.read_bytes()).hexdigest()==protocol['chapter']
    metrics=list(csv.DictReader((root/'metrics.csv').open(encoding='utf-8-sig')))
    changes=list(csv.DictReader((root/'paired.csv').open(encoding='utf-8-sig')))
    seen=Counter()
    for group,streams in [('original',range(4,7)),('independent',range(7,10))]:
        with np.load(source('v1_test_'+str(streams[0]))/'query_embeddings_v1.npz') as vec:
            emb=dict(zip(vec['query_texts'].tolist(),vec['embeddings']))
        for env in ('normal','heavy'):
            out=Counter()
            lat={'on':[],'off':[]}
            for i in streams:
                s=f'v1_test_{i}'
                assert (s,env,'gate','adaptive') in JOBS
                with (source(s)/'streams'/(s+'.jsonl')).open(encoding='utf8') as f:
                    req={q['req_id']:q for q in map(json.loads,f)}
                traces={}
                for arm in lat:
                    p=root/arm/f'{s}__{env}__gate__adaptive.csv.gz'
                    with gzip.open(p,'rt',encoding='utf8') as f:
                        traces[arm]=list(csv.DictReader(f))
                    assert list(req)==[x['req_id'] for x in traces[arm]]
                    for x in traces[arm]:
                        seen[arm]+=1
                        lat[arm].append(float(x['fg_ms']))
                        if x['kind']=='miss':
                            continue
                        out[arm+'_bad' if int(x['unsafe']) else arm+'_safe']+=1
                        if x['kind']!='semantic':
                            continue
                        q,r=req[x['req_id']],req[x['source']]
                        u=float(np.dot(emb[q['query_text']],emb[r['query_text']]))
                        a,b=[terms(t['query_text'],t['domain']) for t in (q,r)]
                        assert u>=.92 and (not a or not b or a==b)
                        v=1-(1-u)/3 if a and b else u
                        z=max(0,min(1,(v-.92)/.08))
                        alpha,beta=max(.02,.95*(1-z)**1.5),8+32*z
                        prior=(alpha+1.645*math.sqrt(alpha*beta/(alpha+beta+1)))/(alpha+beta)
                        if prior>.03:
                            assert arm=='on' and not (a and b)
                            out['flips']+=1
                            out['flips_bad']+=int(x['unsafe'])
                for a,b in zip(traces['on'],traces['off']):
                    out['new']+=a['unsafe']=='1' and b['unsafe']=='0'
                    out['removed']+=a['unsafe']=='0' and b['unsafe']=='1'
            for arm,t in lat.items():
                row=next(x for x in metrics if (x['sample'],x['env'],x['method'])==(group,env,arm))
                assert len(t)==45000
                assert int(row['safe'])==out[arm+'_safe'] and int(row['unsafe_reuses'])==out[arm+'_bad']
                assert abs(math.fsum(t)/45000-float(row['mean_ms']))<1e-6
                assert sorted(t)[round(.95*44999)]==float(row['p95_ms'])
                assert int(row['feedback_total_flips'])==(out['flips'] if arm=='on' else 0)
            change=next(x for x in changes if (x['sample'],x['env'])==(group,env))
            assert out['new']==int(change['new_bad']) and out['removed']==int(change['removed_bad'])
            assert abs(100*(1-math.fsum(lat['on'])/math.fsum(lat['off']))-float(change['saved_pct']))<1e-8
            print(group,env,dict(out))
    assert seen['on']==seen['off']==180000
    print('Verified:',dict(seen))


if __name__=='__main__':
    if not __debug__ or not sys.argv[1].isidentifier():
        raise ValueError('Keep assertions enabled and specify a batch name')
    audit(HERE/sys.argv[1])
