"""Uncensored replacement series for affected templates, plus one complete stress sweep."""
import json
import shlex
import subprocess
import sys
import time
from pathlib import Path

from dual_run import model
from dual_run.runtime import RemoteTools,digest
from sim.run_safe_reuse import write_json
from .prepare import folder,HOME,sha,lines
from .profile import read,enabled


def schedule(dest):
    spec=read(dest/'protocol.json')
    work=[]
    for tier,cap in [('normal',5000),('window',15000)]:
        affected={t['key'] for t in lines(dest/tier/'receipts.jsonl')
                  if not t['concurrency'] and (t['error'] or t['database_ms']>=cap*.95)}
        if read(dest/tier/'start.json').get('uncapped'):
            affected=set()
        for rnd,keys in enumerate(spec['plans']['normal' if tier=='normal' else 'heavy']):
            work.extend((tier,rnd,k) for k in keys if k in affected)
    work.extend(('heavy',1,k) for k in spec['plans']['heavy'][1])
    return work


def start(dest):
    enabled()
    assert all((dest/env/'end.json').is_file() for env in ('normal','window'))
    spec=read(dest/'protocol.json')
    db=read(dest/'window/backend.json')
    jobs={t['key']:t for t in spec['sql']}
    work=schedule(dest)
    questions={env:[jobs[k] for k in sorted({t[2] for t in work if t[0]==env})]
               for env in ['normal','window','heavy']}
    params=dict(source=spec['source'],sha=dict(spec['sha'],window=db['stats']['sha256']),
                window=db['path'],questions=questions)
    out=dest/'supplement'
    out.mkdir(exist_ok=False)
    program=HOME/'uncapped.py'
    write_json(out/'start.json',dict(time=time.time(),server=sha(program),client=sha(Path(__file__)),
               spec=sha(dest/'protocol.json'),work=work,query_timeout=None,client_timeout=None,sha=params['sha']))
    cmd=('env CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 '
         'nice -n 8 /data1/jgd/workplace/agent_tools_20261216/env/bin/python -B -u -c '
         +shlex.quote(program.read_text(encoding='utf8')))
    with subprocess.Popen([*model.SSH,'gpu04',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(json.dumps(params).encode()+b'\n')
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith(b'READY '):
                    info=json.loads(line[6:])
                    write_json(out/'backend.json',info)
                    break
                print(line.decode('utf8','replace')[:200],flush=True)
            else:
                raise RuntimeError('Cannot open supplemental service')
            api=RemoteTools(out,isolated=(info['path'],info['port']))
            try:
                assert api.status==dict(query_timeout=None,read_only=True)
                api.http.timeout=None
                if api.http.sock:
                    api.http.sock.settimeout(None)
                with (out/'receipts.jsonl').open('x',encoding='utf8') as f:
                    for tier,rnd,k in work:
                        t=jobs[k]
                        print('starting',tier,rnd,k,time.time(),flush=True)
                        a=api.request('sql',permission=t['permission'],snapshot=tier,sql=t['sql'])
                        row=dict(**api.calls[-1],key=k,tier=tier,round=rnd,concurrency=0,columns=a['columns'],
                                  rows=len(a['rows']),truncated=a['truncated'],error=a['error'],
                                  empty=not a['rows'] or all(v is None for r in a['rows'] for v in r),
                                  result=digest([a['columns'],a['rows']]))
                        print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                        print('done',tier,rnd,k,row['client_ms'],row['error'],flush=True)
            finally:
                api.close()
        finally:
            proc.stdin.close()
            proc.wait(timeout=90)
        assert proc.returncode==0
    write_json(out/'end.json',dict(time=time.time(),count=len(work)))


if __name__=='__main__':
    start(folder(sys.argv[1]))
