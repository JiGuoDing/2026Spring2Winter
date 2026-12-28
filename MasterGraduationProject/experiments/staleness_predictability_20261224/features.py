"""Construct decision-time features from allowlisted fields. Labels are joined afterwards."""
import csv,gzip,json,hashlib
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path
from functools import lru_cache
from bisect import bisect_right
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
REF=ROOT/'sim/results/result_key_v2_20261221'
DATA=ROOT/'dataset/v1_long_v12'
CHAPTER=ROOT/'thesis/ch1/第一章_改后初稿_第六版.md'
VAL='v1_val_2'
STYLES={'original':['v1_test_'+str(i) for i in range(4,7)],'independent':['v1_test_'+str(i) for i in range(7,10)]}
CONDITIONS={'primary':('normal','adaptive'),'heavy':('heavy','adaptive'),'uncapped':('normal','subject_only')}
TYPES=['metric_revision','data_row_change','codebook_revision','schema_change','lineage_switch']
FEATURES={
 'age_min':'回答年龄（分钟）','exposure':'原时效评分','domain_daily':'历史日均同域通知数',
 'since_domain':'生成后同域通知数','since_global':'生成后全局通知数',
 'domain_1h':'近一小时同域通知数','domain_6h':'近六小时同域通知数',
 'global_1h':'近一小时全局通知数','domain_surge':'近一小时同域通知数与历史预期之比',
 'doc_n':'来源回答检索到的文档数','metric_n':'其中指标文档数',
 'doc_6h':'生成前六小时来源文档收到的通知数','doc_24h':'生成前一天来源文档收到的通知数',
 'doc_ever':'本流生成前曾更新的来源文档数','semantic':'语义命中（对照精确命中）',
 'since_metric_revision':'生成后同域指标修订数','since_data_row_change':'生成后同域数据行变更数',
 'since_codebook_revision':'生成后同域码表修订数','since_schema_change':'生成后同域表结构变更数',
 'since_lineage_switch':'生成后同域血缘切换数'}
MODELS={
 'age_domain':['age_min','domain_daily','since_domain'],
 'with_recent':['age_min','domain_daily','since_domain','domain_1h','domain_6h','global_1h'],
 'with_docs':['age_min','domain_daily','since_domain','domain_1h','domain_6h','global_1h','doc_n','metric_n','doc_6h','doc_24h','doc_ever'],
 'with_types':['age_min','domain_daily','since_domain','domain_1h','domain_6h','global_1h']+['since_'+v for v in TYPES]}
def read(p):return json.loads(p.read_bytes())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,obj):
    with p.open('x',encoding='utf8') as f:json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)
def table(p,rows):
    with p.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def ts(v):return int(datetime.fromisoformat(v.replace('Z','+00:00')).timestamp())
def lines(p):
    with p.open(encoding='utf-8-sig') as f:return list(map(json.loads,f))
def paths(s,c):
    folder=DATA if s==VAL or s in STYLES['original'] else REF/'holdout'
    e,m=CONDITIONS[c]
    trace=REF/'validation/exp1_normal_grid_2.csv.gz' if s==VAL else REF/'runs'/f'{s}__{e}__gate__{m}.csv.gz'
    return folder/'streams'/f'{s}.jsonl',folder/'updates'/f'{s}_updates.jsonl',trace
@lru_cache(None)
def manifests():
    h=read(REF/'historical.json')
    for line in (REF/'SHA256SUMS').read_text(encoding='utf8').splitlines():
        sha,k=line.split('  ',1)
        h[(REF/k).relative_to(ROOT).as_posix()]=sha
    return h
def verify(p):
    sha=manifests()[p.relative_to(ROOT).as_posix()]
    if digest(p)!=sha:assert hashlib.sha256(p.read_bytes().replace(b'\r\n',b'\n')).hexdigest()==sha,p
@lru_cache(None)
def metadata():
    verify(DATA/'docs_v1_long.jsonl')
    return {d['doc_id']:d['doc_type'] for d in lines(DATA/'docs_v1_long.jsonl')}
def daily():
    p,u,_=paths(VAL,'primary')
    start=ts(json.loads(p.open(encoding='utf8').readline())['timestamp'])
    h=Counter(v['domain'] for v in lines(u) if start<=ts(v['timestamp'])<start+86400)
    assert dict(h)==dict(read(REF/'validation/settings.json')['daily'])
    return dict(h)

def build(q,notices,hits,rates):
    # Only past notifications are inserted. Store a snapshot of the dependency history
    # at the source request. The current request's retrieval results are never predictors.
    bydoc=defaultdict(list); dom=defaultdict(list); types=Counter()
    times=[];origins={};out=[]
    seq=sorted(notices,key=lambda v:v[0])
    def count(a,t,window):return len(a)-bisect_right(a,t-window)
    last=-1
    for rid,t,domain,docs in q:
        assert t>=last;last=t
        while len(times)<len(seq) and seq[len(times)][0]<=t:
            when,d,doc,op=seq[len(times)]
            times.append(when);dom[d].append(when);bydoc[doc].append(when);types[d,op]+=1
        if rid not in hits:continue
        kind,sid=hits[rid]
        if kind=='miss':
            assert docs
            origins[rid]=(t,domain,len(dom[domain]),len(times),[types[domain,op] for op in TYPES],
                len(docs),sum(metadata()[d]=='metric' for d in docs),
                sum(count(bydoc[d],t,21600) for d in docs),sum(count(bydoc[d],t,86400) for d in docs),
                sum(bool(bydoc[d]) for d in docs))
            continue
        assert kind in ('semantic','exact')
        old,d,n,alln,typ,nd,nm,h6,h24,ever=origins[sid]
        assert d==domain
        age=t-old;since=len(dom[d])-n
        h=count(dom[d],t,3600)
        x=[age/60,(rates[d]*age/86400+since)/2,rates[d],since,len(times)-alln,
           h,count(dom[d],t,21600),count(times,t,3600),24*h/rates[d],nd,nm,h6,h24,ever,int(kind=='semantic')]
        x.extend(types[d,op]-v for op,v in zip(TYPES,typ))
        assert len(x)==len(FEATURES) and min(x)>=0
        out.append((rid,sid,dict(zip(FEATURES,x))))
    return out

def dataset(s,c,rates):
    p,u,path=paths(s,c)
    for f in (p,u,path):verify(f)
    requests=lines(p);updates=lines(u)
    with gzip.open(path,'rt',encoding='utf-8-sig') as f:trace=list(csv.DictReader(f))
    assert len(trace)==(7199 if s==VAL else 15000)
    assert [q['req_id'] for q in requests[-len(trace):]]==[x['req_id'] for x in trace]
    q=[(x['req_id'],ts(x['timestamp']),x['domain'],frozenset(x['observed_doc_ids'])) for x in requests]
    notices=[(ts(x['timestamp']),x['domain'],x['doc_id'],x['change_type']) for x in updates]
    decisions={x['req_id']:(x['kind'],x['source']) for x in trace}
    feat=build(q,notices,decisions,rates)
    assert len(feat)==sum(x['kind']!='miss' for x in trace)
    # Offline outcome audit. No eval-only fields reach build().
    truth=defaultdict(list)
    for x in updates:
        truth[x['doc_id']].append((ts(x['eval_only']['effective_at']),x['new_ver'],ts(x['timestamp']),x['event_id']))
    for a in truth.values():a.sort()
    req={x['req_id']:x for x in requests}
    rows={x['req_id']:(i,x) for i,x in enumerate(trace)}
    def version(doc,t):return max([1]+[v for f,v,z,k in truth[doc] if f<=t])
    values=defaultdict(list)
    for rid,sid,x in feat:
        i,row=rows[rid];src=req[sid];now=req[rid]
        t0=ts(src['timestamp']);t=ts(now['timestamp'])
        assert src['eval_only']['task_id']==now['eval_only']['task_id']
        assert src['snapshot']==now['snapshot']
        assert set(src['observed_doc_ids'])=={v.split('#')[0] for v in src['observed_rag_chunks']}
        assert not any(t0<z<=t for doc in src['observed_doc_ids'] for _,_,z,_ in truth[doc])
        if c!='uncapped':assert x['exposure']<=2+1e-10
        changed={d for d in src['eval_only']['gold_doc_ids'] if version(d,t)!=version(d,t0)}
        assert int(row['unsafe'])==int(row['stale'])==bool(changed)
        late=any(z>t for d in changed for f,v,z,k in truth[d] if t0<f<=t and v==version(d,t))
        omitted=any(d not in src['observed_doc_ids'] for d in changed)
        causes={k for d in changed for f,v,z,k in truth[d] if t0<f<=t and v==version(d,t)}
        assert bool(causes)==bool(changed)
        for k,v in dict(**x,y=int(bool(changed)),idx=i,source=sid,domain=src['domain'],
                        late=int(late),omitted=int(omitted),events=','.join(sorted(causes))).items():
            values[k].append(v)
    return {k:np.asarray(a) for k,a in values.items()}
