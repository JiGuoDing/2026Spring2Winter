"""Supplement the 56M/month stress test, sequentially after the main calibration."""
import json
from pathlib import Path
import shlex
import subprocess
import sys
import time
from dual_run import model
from dual_run.runtime import RemoteTools,digest
from sim.run_safe_reuse import write_json
from .prepare import folder,HOME,sha
from .profile import read


def start(dest):
    assert __debug__ and (dest/'normal/end.json').is_file()
    assert any((dest/name/'end.json').is_file() for name in ('rag','rag_retry'))
    spec=read(dest/'protocol.json')
    jobs={t['key']:t for t in spec['sql'] if t['invoice']}
    out=dest/'window'
    out.mkdir(exist_ok=False)
    program=HOME/'invoice_window.py'
    write_json(out/'start.json',dict(time=time.time(),server=sha(program),client=sha(Path(__file__)),
               spec=sha(dest/'protocol.json'),monthly=3200000,timeout=None,uncapped=True))
    cmd=('env CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 '
         'nice -n 8 /data1/jgd/workplace/agent_tools_20261216/env/bin/python -B -u -c '
         +shlex.quote(program.read_text(encoding='utf8')))
    with subprocess.Popen([*model.SSH,'gpu04',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        try:
            proc.stdin.write(json.dumps(dict(source=spec['source'],sha=spec['sha'],sql=list(jobs.values()))).encode()+b'\n')
            proc.stdin.flush()
            for line in proc.stdout:
                if line.startswith(b'READY '):
                    info=json.loads(line[6:])
                    assert info['parent']==spec['sha']['heavy'] and info['plans'].keys()==jobs.keys()
                    write_json(out/'backend.json',info)
                    break
                print(line.decode('utf8','replace')[:200],flush=True)
            else:
                raise RuntimeError('window build failed')
            api=RemoteTools(out,isolated=(info['path'],info['port']))
            try:
                assert api.status['sha256']==info['stats']['sha256']
                assert api.status['timeout'] is None
                api.http.timeout=None
                if api.http.sock:
                    api.http.sock.settimeout(None)
                with (out/'receipts.jsonl').open('x',encoding='utf8') as f:
                    for rnd,order in enumerate(spec['plans']['heavy']):
                        for k in order:
                            t=jobs[k]
                            a=api.request('sql',permission=t['permission'],snapshot='window',sql=t['sql'])
                            row=dict(**api.calls[-1],key=k,round=rnd,concurrency=0,columns=a['columns'],
                                    rows=len(a['rows']),truncated=a['truncated'],error=a['error'],
                                    empty=not a['rows'] or all(v is None for r in a['rows'] for v in r),
                                    result=digest([a['columns'],a['rows']]))
                            print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                        print('window round',rnd,flush=True)
            finally:
                api.close()
        finally:
            proc.stdin.close()
            proc.wait(timeout=90)
        assert proc.returncode==0
    write_json(out/'end.json',dict(time=time.time(),probes=[]))


if __name__=='__main__':
    start(folder(sys.argv[1]))
