"""A loopback-only frozen-query endpoint. Same SQL executor and HTTP protocol as the main study."""
from window_db import HERE, APP, OLD, ro, sha
import json
import sys
import secrets
import threading
import tempfile
import sqlite3
from pathlib import Path
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(APP))
import exp3_engine as eng
from gpu04_service import Handler

Q=json.loads((HERE/'queries.json').read_text())
queries={s['sql'] for s in Q.values()}
cases={'0':OLD,**{n:HERE/f'pilot{n}.sqlite' for n in sys.argv[1:]}}
class Service:
    def dispatch(self,name,params):
        if name=='health':
            return dict(pilot=list(cases),timeout=eng.executor.TIMEOUT_SECONDS)
        if name!='sql' or params['sql'] not in queries:
            raise ValueError('Not a pilot query')
        return eng.executor.execute(str(cases[params['snapshot']]),params['sql'])


if __name__=='__main__':
    root=Path(tempfile.mkdtemp(dir=HERE.parent,prefix='check_'))
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.tools=Service()
        server.auth='Bearer '+secrets.token_hex(32)
        (root/'service.auth').write_text(server.auth+'\n')
        print(json.dumps([str(root),server.server_port]),flush=True)
        sys.stdout=(root/'service.log').open('a',buffering=1)
        th=threading.Thread(target=server.serve_forever,daemon=True)
        th.start()
        try: sys.stdin.readline()
        finally:
            server.shutdown()
            th.join()
            (root/'service.auth').unlink()
