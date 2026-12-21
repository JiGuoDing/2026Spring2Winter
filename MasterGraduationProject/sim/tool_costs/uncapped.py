"""Temporary read-only SQL endpoint for the explicitly selected calibration queries."""
from http.server import ThreadingHTTPServer
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading


def sha(p):
    with p.open('rb') as handle:
        return hashlib.file_digest(handle,'sha256').hexdigest()


def serve():
    os.umask(0o077)
    root=Path('/data1/jgd/workplace')
    policy=root/'exp3_policy_20261220_113144'
    app=root/'agent_scale_20261216/app/darp_eval/exp3_multiscene'
    sys.path[:0]=[str(policy),str(app)]
    import exp3_engine as eng
    from gpu04_service import Handler,Tools
    job=json.loads(sys.stdin.buffer.readline())
    assert sha(policy/'gpu04_service.py')==job['source']['gpu04_service.py']
    assert sha(Path(eng.executor.__file__))==job['source']['executor.py']
    assert sha(Path(eng.__file__))==job['source']['exp3_engine.py']
    assert re.fullmatch('/data1/jgd/workplace/check_[a-z0-9_]+',job['window'])
    db={'heavy':policy/'full/db/base_v0.sqlite',
        'window':Path(job['window'])/'invoice_window.sqlite',
        'normal':root/'exp3_sql_20261220_101928/full/db/base_v0.sqlite'}
    allowed=set()
    plans={}
    for env,questions in job['questions'].items():
        if not questions:
            continue
        assert sha(db[env])==job['sha'][env]
        con=eng.executor.open_readonly(str(db[env]))
        assert con.execute('PRAGMA query_only').fetchone()==(1,)
        plans[env]={}
        for j in questions:
            s,e=eng.executor.analyze(j['sql'])
            assert not e and j['permission'] in eng.PRIV_MAP
            plans[env][j['key']]=con.execute('EXPLAIN QUERY PLAN '+s).fetchall()
            allowed.add((env,j['sql'],j['permission']))
        con.close()
        print('verified',env,flush=True)

    class Calibration(Tools):
        def __init__(self):
            self.snapshots=db
            self.sql_timeout=float('inf')
        def dispatch(self,name,params):
            if name=='health':
                return dict(query_timeout=None,read_only=True)
            if name!='sql' or (params['snapshot'],params['sql'],params['permission']) not in allowed:
                raise ValueError('Outside calibration scope')
            return super().dispatch(name,params)

    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.tools=Calibration()
        server.auth='Bearer '+secrets.token_hex(32)
        folder=Path(tempfile.mkdtemp(prefix='check_',dir=root))
        auth=folder/'service.auth'
        auth.write_text(server.auth+'\n')
        print('READY '+json.dumps(dict(path=str(folder),port=server.server_port,pid=os.getpid(),
                     plans=plans,query_timeout=None)),flush=True)
        sys.stdout=open(folder/'service.log','a',buffering=1)
        th=threading.Thread(target=server.serve_forever,daemon=True)
        th.start()
        try:
            sys.stdin.buffer.readline()
        finally:
            server.shutdown()
            th.join()
            auth.unlink()


if __name__=='__main__':
    serve()
