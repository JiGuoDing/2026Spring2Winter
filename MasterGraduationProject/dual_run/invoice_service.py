"""SSH-attached diagnostic endpoint. It accepts only the frozen invoice queries."""
from invoice_data import HERE,OLD,PLAN,ro,sha
import json
import secrets
import sys
import tempfile
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer
app=HERE.parent/'agent_scale_20261216/app/darp_eval/exp3_multiscene'
sys.path.append(str(app))
import exp3_engine as eng
from gpu04_service import Handler


def profile(mode):
    if mode=='full':
        p=HERE/'full/db/base_v0.sqlite'
        source=json.loads((HERE/'full/db_manifest.json').read_bytes())['snapshots']['db/base_v0.sqlite']
        assert sha(p)==source['sha256']
        return {k:(p,q,source['sha256'])for k,q in PLAN['queries'].items()}
    levels=PLAN['tiers'] if mode=='pilot' else [PLAN['backup']]
    options={}
    for tier in levels:
        p=HERE/f'april{tier}.sqlite'
        meta=json.loads(p.with_suffix('.json').read_bytes())
        assert meta['sha256']==sha(p)
        options[str(tier)]=(p,PLAN['queries']['04'],meta['sha256'])
    if mode=='pilot':
        base=OLD/'db/base_v0.sqlite'
        summary=json.loads((OLD/'db_manifest.json').read_bytes())
        h=summary['snapshots']['db/base_v0.sqlite']['sha256']
        assert sha(base)==h
        options['normal']=(base,PLAN['queries']['04'],h)
    return options


class Endpoint:
    def __init__(self,mode):
        self.cases=profile(mode)

    def dispatch(self,name,params):
        if name=='health':
            return dict(inputs={k:h for k,(_,_,h)in self.cases.items()},plan=sha(HERE/'policy_plan.json'),
                        timeout=PLAN['timeout_seconds'],executor=sha(Path(eng.executor.__file__)))
        if name!='sql' or params['permission']!=PLAN['permission']:
            raise ValueError('Invalid probe')
        k=params['snapshot']
        p,sql,_=self.cases[k]
        if params['sql']!=sql:
            raise ValueError('Unregistered query')
        return eng.executor.execute(str(p),sql,timeout_s=5 if k=='normal' else PLAN['timeout_seconds'])


if __name__=='__main__':
    service=Endpoint(sys.argv[1])
    folder=Path(tempfile.mkdtemp(dir=HERE.parent,prefix='check_'))
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.tools=service
        server.auth='Bearer '+secrets.token_hex(32)
        (folder/'service.auth').write_text(server.auth+'\n')
        print(json.dumps([str(folder),server.server_port]),flush=True)
        sys.stdout=(folder/'service.log').open('a',buffering=1)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            sys.stdin.readline()
        finally:
            server.shutdown()
            worker.join()
            (folder/'service.auth').unlink()
