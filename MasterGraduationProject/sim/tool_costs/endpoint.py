"""Calibration-only loopback service on gpu04. Run via attached SSH, no deployment."""
import base64
import gzip
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer


def serve():
    os.umask(0o077)
    root = Path('/data1/jgd/workplace')
    job = json.loads(gzip.decompress(base64.b64decode(sys.stdin.buffer.readline())))
    app = root/'agent_scale_20261216/app/darp_eval/exp3_multiscene'
    policy = root/'exp3_policy_20261220_113144'
    sys.path[:0] = [str(policy), str(app)]
    import exp3_engine as eng
    from gpu04_service import Handler
    from scaled_retrieval import ScaleTools

    def sha(path):
        with path.open('rb') as f:
            return hashlib.file_digest(f,'sha256').hexdigest()

    hashes = {p.name:sha(p) for p in [app/'scaled_retrieval.py', policy/'gpu04_service.py',
                                     Path(eng.executor.__file__), Path(eng.__file__)]}
    assert hashes == job['source'], hashes
    paths, plans = {}, {}
    for env, batch in [('normal','exp3_sql_20261220_101928'),('heavy',policy.name)]:
        path = root/batch/'full/db/base_v0.sqlite'
        assert sha(path)==job['sha'][env]
        paths[env] = str(path)
        db = eng.executor.open_readonly(str(path))
        assert db.execute('pragma query_only').fetchone()[0]==1
        plans[env]={}
        for t in job['sql']:
            if env=='heavy' and not t['invoice']:
                continue
            stmt, err = eng.executor.analyze(t['sql'])
            assert err is None, (t['key'], err)
            plans[env][t['key']] = db.execute('EXPLAIN QUERY PLAN '+stmt).fetchall()
        db.close()
        print('VERIFIED',env,len(plans[env]),flush=True)

    folder = Path(tempfile.mkdtemp(prefix='check_',dir=root))
    (folder/'docs').mkdir()
    (folder/'db').symlink_to(root/'exp3_sql_20261220_101928/full/db')
    (folder/'SCHEMA_CONTRACT.json').symlink_to(app/'SCHEMA_CONTRACT.json')
    (folder/'docs/docs_v0.jsonl').write_text(''.join(json.dumps(d,ensure_ascii=False)+'\n' for d in job['docs']))
    (folder/'docs/docs_events.jsonl').write_text('')
    eng.EXP_DIR=folder
    allowed = {(t['permission'],t['sql']) for t in job['sql']}

    class ReadTools(ScaleTools):
        def dispatch(self,name,params):
            if name=='sql':
                sql = params['sql']
                if (params['permission'],sql) not in allowed or params['permission'] not in eng.PRIV_MAP:
                    raise ValueError('not a calibration query')
                env = params['snapshot']
                return eng.executor.execute(paths[env],sql,timeout_s=float('inf'))
            if name not in ('health','rag'):
                raise ValueError('unknown tool')
            return super().dispatch(name,params)

    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.tools=ReadTools()
        assert len(server.tools.catalog)==1
        server.auth='Bearer '+secrets.token_hex(32)
        auth=folder/'service.auth'
        auth.write_text(server.auth+'\n')
        meta=dict(path=str(folder),port=server.server_port,catalog=next(iter(server.tools.catalog)),
                  pid=os.getpid(),source=hashes,plans=plans,sha=job['sha'])
        print('READY '+json.dumps(meta),flush=True)
        sys.stdout=open(folder/'service.log','a',buffering=1)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            sys.stdin.buffer.readline()
        finally:
            server.shutdown()
            worker.join()
            auth.unlink()  # ephemeral credential created above for this service only


if __name__=='__main__':
    serve()
