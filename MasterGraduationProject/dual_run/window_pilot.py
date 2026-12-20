"""Local controller for the isolated SQL workload. No cache policy is consulted."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median,mean
import math
import json
import random
import re
import subprocess
import sys
import time
from .runtime import RemoteTools,append,save,read,digest,clock,elapsed
from . import model,isolated
from .trial_audit import match_logs
from gpu04_client import service_records

GROUPS=[['sql_tickets_101','sql_refund_7d'],['sql_inv_2024-04','sql_sales'],['sql_store_rank','sql_region_rank']]


def summary(rows):
    groups=defaultdict(list)
    for x in rows:
        if x['stage']=='measure':
            groups[x['n'],x['threads'],x['query']].append(x)
    result=[]
    for (n,threads,query),g in sorted(groups.items()):
        assert len(g)==20
        s=dict(n=n,threads=threads,query=query,n_req=len(g),errors=sum(bool(x['error']) for x in g))
        assert len({x['digest'] for x in g if not x['error']})<=1
        for f in ('client_ms','service_ms','execution_ms'):
            values=sorted(x[f] for x in g)
            s[f]=[median(values),mean(values),values[math.ceil(.95*len(g))-1]]
        result.append(s)
    return result


def decide(stats):
    levels={}
    options=[]
    for n in sorted({s['n'] for s in stats},key=int):
        rows={s['query']:s for s in stats if s['n']==n and s['threads']==1}
        levels[n]=l=[mean(rows[q]['client_ms'][0] for q in group) for group in GROUPS]
        if int(n)>0 and l[0]<l[1]<l[2] and 1000<=l[2]<=3000 and not any(x['errors'] for x in rows.values()):
            options.append(n)
    return dict(levels=levels,selected=options[0] if options else None)


def run(root,name,scales,parallel):
    assert re.fullmatch('exp3_sql_[0-9_]+',root.name) and all(s.isdigit() for s in scales)
    folder=root/name
    folder.mkdir(exist_ok=False)
    q=read(root/'queries.json')
    rng=random.Random(20261220)
    cmd=(f'cd {isolated.BASE}/{root.name} && umask 077 && env TMPDIR="$PWD" CUDA_VISIBLE_DEVICES="" '
         f'OPENBLAS_NUM_THREADS=1 nice -n 5 {isolated.BASE}/agent_tools_20261216/env/bin/python '
         '-B -u window_pilot_server.py '+' '.join(scales))
    proc=subprocess.Popen([*model.SSH,'-o','ConnectTimeout=15','gpu04',cmd],stdout=subprocess.PIPE,stdin=subprocess.PIPE)
    clients=[]
    rows=[]
    try:
        address=json.loads(proc.stdout.readline())
        for i in range(4 if parallel else 1):
            clients.append(RemoteTools(folder/str(i),shared=clients[0] if i else None,isolated=address))
        assert clients[0].status['timeout']==5
        save(folder/'endpoint.json',dict(path=address[0],status=clients[0].status))
        def one(api,stage,idx,n,k,w,rep):
            s=q[k]
            out=api.request('sql',snapshot=n,sql=s['sql'],permission=s['permission'])
            if n=='0' and not out['error']:assert s['rows']==out['rows']
            return dict(stage=stage,round=idx,n=n,query=k,threads=w,index=rep,**api.calls[-1],
                        execution_ms=out['elapsed_ms'],error=out['error'] or out['truncated'],
                        result=out['rows'],digest=digest([out['columns'],out['rows']]))
        def record(row):
            rows.append(row)
            append(folder/'requests.jsonl',row)
            if row['stage']=='probe' or len(rows)%40==0:
                print(time.strftime('%T'),len(rows),row['n'],row['query'],round(row['client_ms']),row['error'],flush=True)
        configs=['0',*scales]
        for n in configs:
            for k in q:
                record(one(clients[0],'probe',0,n,k,1,0))
        for i in range(2):
            for n in configs:
                for k in q:
                    record(one(clients[0],'warm',0,n,k,1,i))
        for w in ([2,4] if parallel else [1]):
            for i in range(4):
                rng.shuffle(configs)
                for n in configs:
                    seq=list(q)*5
                    rng.shuffle(seq)
                    start=clock()
                    def worker(j):
                        return [one(clients[j],'measure',i+1,n,seq[idx],w,idx) for idx in range(j,len(seq),w)]
                    with ThreadPoolExecutor(max_workers=w) as pool:
                        batch=list(pool.map(worker,range(w)))
                    ms=elapsed(start)
                    append(folder/'wall.jsonl',dict(n=n,threads=w,round=i+1,count=len(seq),ms=ms))
                    for block in batch:
                        for row in block:record(row)
        stats=summary(rows)
        save(folder/'summary.json',stats)
        all_calls=[x for c in clients for x in c.calls]
        for retry in range(3):
            try:
                payload=subprocess.check_output([*model.SSH,'-n','-o','ConnectTimeout=12','gpu04',
                        'cat '+address[0]+'/service.log'],timeout=30,stdin=subprocess.DEVNULL)
                break
            except (OSError,subprocess.SubprocessError):
                if retry==2:raise
        server=list(service_records(payload.splitlines()))
        match_logs(all_calls,server,set())
        save(folder/'server.json',server)
        if not parallel:
            save(folder/'decision.json',decide(stats))
            print(decide(stats))
        print('matched',len(all_calls))
    finally:
        for c in reversed(clients):
            c.close()
        proc.stdin.close()
        proc.wait(timeout=45)


if __name__=='__main__':
    run(Path(sys.argv[1]),sys.argv[2],sys.argv[4:],sys.argv[3]=='parallel')
