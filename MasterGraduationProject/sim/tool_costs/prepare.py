"""Freeze calibration inputs; start an attached temporary tool service, never inference."""
import base64
from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import random
import re
import shlex
import subprocess
import sys
import time
from dual_run import model,release
from dual_run.runtime import EXP,ROOT,eng
from sim.run_safe_reuse import write_json

HOME=Path(__file__).resolve().parent
V=ROOT/'dataset/v1_long_v12'
STREAM=V/'streams/v1_val_2.jsonl'

def lines(p):
    with p.open(encoding='utf8') as f:
        yield from map(json.loads,f)

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def folder(name):
    if not re.fullmatch('[a-zA-Z0-9_]+',name):
        raise ValueError(name)
    return HOME/'calibration'/name

def freeze(dest):
    dest.mkdir(parents=True,exist_ok=False)
    hashes={}
    for mode in ('normal','heavy'):
        data=dict(release.files(mode))
        hashes[mode]=json.loads(data['candidate/db_manifest.json'])['snapshots']['db/base_v0.sqlite']['sha256']
    source={p.name:sha(p) for p in (EXP/'scaled_retrieval.py',EXP/'gpu04_service.py',ROOT/'dataset/db/executor.py')}
    source['exp3_engine.py']='61fbf3586889cb312afe855bb729aa13431d9efd31309df7b0d0c03de1c21767'
    taskfile=ROOT/'dataset/tasks/tasks.jsonl'
    sql=[dict(key=t['task_id'],sql=t['gold_sql'],columns=t['expected_columns'],permission=t['permission'],
              difficulty=t['difficulty'],invoice='fact_invoices' in t['gold_sql'].lower())
         for t in lines(taskfile) if t['difficulty']!='single_table']
    assert len(sql)==140 and sum(t['invoice'] for t in sql)==10
    groups=defaultdict(dict)
    for q in lines(STREAM):
        groups[q['domain'],q['permission']].setdefault(q['query_text'],q['req_id'])
    rag=[]
    for (d,p),qs in sorted(groups.items()):
        # Equally spaced order statistics of distinct validation questions by length.
        pool=sorted(qs,key=lambda x:(len(x),x))
        n=min(17,len(pool))
        for j in range(n):
            text=pool[(2*j+1)*len(pool)//(2*n)]
            rag.append(dict(key=qs[text],query=text,domain=d,permission=p))
    assert 200<=len(rag)<=300
    docs=[dict(d,sub_topic=d['doc_type'],region_scope=None,store_scope=None)
          for d in lines(V/'docs_v1_long.jsonl') if d['version']==1]
    assert len(docs)==len({d['doc_id'] for d in docs})==2000
    plans={}
    for env,items,reps in [('normal',sql,10),('heavy',[t for t in sql if t['invoice']],10),('rag',rag,5)]:
        keys=[t['key'] for t in items]
        rng=random.Random(42)
        plans[env]=[rng.sample(keys,len(keys)) for _ in range(reps+1)]
    inputs={str(p.relative_to(ROOT).as_posix()):sha(p) for p in [STREAM,taskfile,V/'docs_v1_long.jsonl',
            V/'paraphrases_2400.jsonl',HOME/'prepare.py',HOME/'endpoint.py',EXP/'gpu04_client.py',
            ROOT/'dataset/costs/model_comparison.json',ROOT/'dataset/costs/model_concurrency_costs.csv']}
    spec=dict(sql=sql,rag=rag,sha=hashes,source=source,plans=plans,inputs=inputs,catalog=eng.sha256_json(docs))
    write_json(dest/'protocol.json',spec)
    return dict(sql=sql,sha=hashes,source=source,docs=docs)

def serve(dest):
    job=freeze(dest)
    cmd=('env CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false '
         'nice -n 5 /data1/jgd/workplace/agent_tools_20261216/env/bin/python -B -u -c '
         +shlex.quote((HOME/'endpoint.py').read_text(encoding='utf8')))
    with subprocess.Popen([*model.SSH,'gpu04',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(base64.b64encode(gzip.compress(json.dumps(job,ensure_ascii=False).encode()))+b'\n')
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith(b'READY '):
                    info=json.loads(line[6:])
                    assert info['catalog']==eng.sha256_json(job['docs'])
                    write_json(dest/'backend.json',info)
                    print('READY',info['pid'],flush=True)
                    break
                print(line.decode('utf8','replace')[:200],flush=True)
            else:
                raise RuntimeError('no endpoint')
            while not (dest/'finished.json').exists() and not (dest/'primary_closed.json').exists():
                assert proc.poll() is None
                time.sleep(3)
        finally:
            proc.stdin.close()
            proc.wait(timeout=90)
    print('endpoint closed',proc.returncode)

if __name__=='__main__':
    assert __debug__
    serve(folder(sys.argv[1]))
