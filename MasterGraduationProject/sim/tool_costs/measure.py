"""Serial template calibration and separate saturated probes, with per-call receipts."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import sys
import time

from dual_run.runtime import RemoteTools, digest, eng
from .prepare import folder, HOME, sha
from sim.run_safe_reuse import write_json


def read(p):
    return json.loads(p.read_bytes())


def run(dest, env):
    backend=read(dest/'backend.json')
    plan=read(dest/'protocol.json')
    assert backend['sha']==plan['sha'] and backend['catalog']==plan['catalog']
    rag=env in ('rag','rag_retry')
    jobs={j['key']:j for j in plan['rag' if rag else 'sql']}
    orders=plan['plans']['rag' if rag else env]
    out=dest/env
    out.mkdir(exist_ok=False)
    write_json(out/'start.json',dict(time=time.time(),program=sha(HOME/'measure.py'),
                                    spec=sha(dest/'protocol.json'),uncapped=True))
    with ExitStack() as stack:
        client=RemoteTools(out,scale=True,isolated=(backend['path'],backend['port']))
        stack.callback(client.close)
        assert client.status['background']==90910 and client.status['rerank'] and client.status['dense']
        write_json(out/'health.json',client.status)
        workers=[client]
        for i in range(1,4):
            conn=RemoteTools(out/str(i),scale=True,shared=client)
            stack.callback(conn.close)
            workers.append(conn)
        for worker in workers:
            worker.http.timeout=None
            if worker.http.sock:
                worker.http.sock.settimeout(None)
        calls=stack.enter_context((out/'receipts.jsonl').open('x',encoding='utf8'))
        def query(api,key):
            job=jobs[key]
            if rag:
                data=api.request('rag',permission=job['permission'],query=job['query'],top_k=8,
                                 filters={'domain':job['domain']},catalog=backend['catalog'])
                hits=data['items']
                assert all(eng.PRIV_MAP[h['permission']]<=eng.PRIV_MAP[job['permission']] and
                           h['domain']==job['domain'] and h['version']==1 for h in hits)
                info=dict(result=data['content_hash'],empty=not hits,error=None,truncated=False,
                          docs=data['doc_ids'],current_hits=[h['doc_id'] for h in hits if h['source']=='current'])
            else:
                data=api.request('sql',permission=job['permission'],snapshot=env,sql=job['sql'])
                info=dict(result=digest([data['columns'],data['rows']]),rows=len(data['rows']),
                          columns=data['columns'],empty=not data['rows'] or
                          all(v is None for row in data['rows'] for v in row),
                          error=data['error'],truncated=data['truncated'])
            return dict(key=key,**api.calls[-1],**info)
        def save(row,rnd,level=0):
            print(json.dumps(dict(row,round=rnd,concurrency=level),ensure_ascii=False),file=calls,flush=True)
        failed=set()
        for rnd,order in enumerate(orders):
            start=time.time()
            for key in order:
                a=query(client,key)
                save(a,rnd)
                if a['empty'] or a['error'] or a['truncated']:
                    if key not in failed:
                        print('CHECK',key,a['empty'],a['error'],a['truncated'],flush=True)
                        failed.add(key)
            print(env,'round',rnd,round(time.time()-start,2),'s',len(failed),'flagged',flush=True)
        probes=[]
        if env!='heavy':
            if rag:
                selected={}
                for j in jobs.values():
                    selected.setdefault((j['domain'],j['permission']),j['key'])
                keys=list(selected.values())
            else:
                keys=[]
                for group in ('join','nested_agg'):
                    subset=[k for k,j in jobs.items() if j['difficulty']==group and k not in failed]
                    keys.extend(subset[i*len(subset)//6] for i in range(6))
            keys=keys*2
            assert len(keys)==24
            for level in [1,2,4]:
                def batch(i):
                    return [query(workers[i],key) for key in keys[i::level]]
                for worker in workers[:level]:
                    worker.request('health')
                with ThreadPoolExecutor(level) as pool:
                    start=time.perf_counter()
                    rows=[row for group in pool.map(batch,range(level)) for row in group]
                    seconds=time.perf_counter()-start
                for a in rows:
                    save(a,-1,level)
                probes.append(dict(concurrency=level,n=len(rows),seconds=seconds))
        write_json(out/'end.json',dict(time=time.time(),flagged=sorted(failed),probes=probes))
        print('COMPLETE',env,flush=True)

if __name__=='__main__':
    assert __debug__ and all(x in ('normal','rag','rag_retry') for x in sys.argv[2:])
    for name in sys.argv[2:]:
        run(folder(sys.argv[1]),name)
