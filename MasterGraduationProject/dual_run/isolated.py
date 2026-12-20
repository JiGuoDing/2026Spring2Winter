"""SSH-attached, loopback-only instances using candidate documents and pinned SQL snapshots."""
import base64
import contextlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from . import model, candidate
from .runtime import Tools, read, save, TransportError, eng
from gpu04_client import service_records

BASE='/data1/jgd/workplace'
REMOTE=r"""
import base64, hashlib, json, os, secrets, sys, tempfile, threading, sqlite3
from pathlib import Path
from http.server import ThreadingHTTPServer
os.umask(0o077)
base = Path('/data1/jgd/workplace')
scale = sys.argv[1]=='scale'
app=base/('agent_scale_20261216' if scale else 'agent_tools_20261216')/'app/darp_eval/exp3_multiscene'
sys.path.insert(0,str(app))
import exp3_engine as eng
profile=sys.argv[4] if len(sys.argv)>4 else None
if profile:
    sys.path.insert(0,str(base/sys.argv[3]))
from gpu04_service import Handler,Tools
if scale:
    from scaled_retrieval import ScaleTools
dbroot=app/'db'
identity={}
if len(sys.argv)>2:
    batch=sys.argv[2]
    dbroot=base/batch/'full/db'
    data=(dbroot.parent/'db_manifest.json').read_bytes()
    for key,entry in json.loads(data)['snapshots'].items():
        p=dbroot.parent/key
        assert p.resolve().is_relative_to(dbroot) and p.stat().st_size==entry['bytes']
        with p.open('rb') as f:
            assert hashlib.file_digest(f,'sha256').hexdigest()==entry['sha256']
    con=eng.executor.open_readonly(str(dbroot/'base_v0.sqlite'))
    assert con.execute('pragma query_only').fetchone()==(1,)
    con.close()
    blocked=eng.executor.analyze('UPDATE fact_refunds SET net_amount=0 WHERE 0')[1] is not None
    assert blocked and eng.executor.TIMEOUT_SECONDS==5
    timeout=eng.executor.TIMEOUT_SECONDS
    if profile:
        assert profile in ('normal','heavy')
        names=set(json.loads(data)['snapshots'])
        assert len(names)==(2 if profile=='heavy' else 9)
        if profile=='heavy':
            assert names=={'db/base_v0.sqlite','db/events/E16.sqlite'}
            Tools.expected_snapshots=2
            Tools.sql_timeout=timeout=15.0
    identity=dict(dataset=batch,db_manifest=hashlib.sha256(data).hexdigest(),query_only=True,
                  write_blocked=blocked,sql_timeout=timeout,
                  executor_sha=hashlib.sha256(Path(eng.executor.__file__).read_bytes()).hexdigest())
root = Path(tempfile.mkdtemp(prefix='check_',dir=base))
(root/'docs').mkdir()
for name in ['db','SCHEMA_CONTRACT.json']:
    (root/name).symlink_to(dbroot if name=='db' else app/name)
for name in ['docs_v0.jsonl','docs_events.jsonl']:
    (root/'docs'/name).write_bytes(base64.b64decode(sys.stdin.buffer.readline(),validate=False))
eng.EXP_DIR=root
# Public field domains from the common base only. Do not reveal target event rows.
db=sqlite3.connect((dbroot/'base_v0.sqlite').resolve().as_uri()+'?mode=ro',uri=True)
fields={}
for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'fact_%'"):
    if not table.replace('_','').isalnum():
        raise ValueError('Bad schema')
    cols=[r[1] for r in db.execute('PRAGMA table_info('+table+')')]
    fields[table]={k:[row[0] for row in db.execute('SELECT DISTINCT '+k+' FROM '+table+' ORDER BY 1')]
                  for k in ('status_code','currency_code') if k in cols}
db.close()
base_schema=eng.Exp3Executor._build_public_table_schema
def schema(self,catalog):
    result=base_schema(self,catalog)
    tables=result['key_table_columns']
    for field in ('currency_code','status_code'):
        result['public_enums'][field]=sorted({v for t in tables for v in fields.get(t,{}).get(field,[]) if v})
    result['status_by_table']={t:fields[t]['status_code'] for t in tables if 'status_code' in fields.get(t,{})}
    return result
eng.Exp3Executor._build_public_table_schema=schema
with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
    server.tools=ScaleTools() if scale else Tools()
    if profile:
        assert set(server.tools.snapshots)==names
        identity.update(profile=profile,service_sha=hashlib.sha256(Path(sys.modules['gpu04_service'].__file__).read_bytes()).hexdigest())
    if identity:
        dispatch=server.tools.dispatch
        def guarded(name,params):
            result=dispatch(name,params)
            return dict(result,**identity) if name=='health' else result
        server.tools.dispatch=guarded
    meta=dict(**identity,path=str(root),port=server.server_port,pid=os.getpid(),catalogs=sorted(server.tools.catalog),
        contract=hashlib.sha256((root/'SCHEMA_CONTRACT.json').read_bytes()).hexdigest(),
        sources={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in app.glob('*.py')})
    server.auth='Bearer '+secrets.token_hex(32)
    (root/'service.auth').write_text(server.auth+'\n')
    print('READY '+json.dumps(meta),flush=True)
    sys.stdout=open(root/'service.log','a',buffering=1)
    t=threading.Thread(target=server.serve_forever,daemon=True)
    t.start()
    try:
        sys.stdin.buffer.readline()
    finally:
        server.shutdown()
        t.join()
        (root/'service.auth').unlink()
"""

def policy_source(root):
    if not (root/'policy_profile.json').exists():
        return None
    spec=read(root/'policy_profile.json')
    if (not re.fullmatch('exp3_policy_[0-9_]+',root.parent.name) or root.name not in ('normal','heavy')
            or spec['profile']!=root.name or not re.fullmatch('exp3_(?:sql|policy)_[0-9_]+',spec['dataset'])
            or (root.name=='heavy')!=(spec['dataset']==root.parent.name)):
        raise ValueError('Invalid policy workload')
    return spec


def start(root,loader=candidate.load):
    folder=root/'candidate'
    contract,docs,changes,_=loader(folder)
    cats={eng.sha256_json(docs)}|{eng.sha256_json(eng.build_active_docs(docs,d)) for d in changes.values()}
    procs=[]
    info={}
    try:
        windowed=(folder/'db_manifest.json').exists()
        spec=policy_source(root)
        if windowed and not spec and not re.fullmatch('exp3_sql_[0-9_]+',root.name):
            raise ValueError('Invalid batch')
        paired=(root/'release.json').is_file() and root.name=='normal'
        for mode in (['scale'] if windowed and not paired else ['light','scale']):
            cmd=('env CUDA_VISIBLE_DEVICES="" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false '
                 f'nice -n 5 {BASE}/agent_tools_20261216/env/bin/python -B -u -c '+shlex.quote(REMOTE)+' '+mode)
            batch=spec['dataset'] if spec else root.name
            if windowed:
                cmd+=' '+batch
            if spec:
                cmd+=' '+root.parent.name+' '+root.name
            proc=subprocess.Popen([*model.SSH,'-o','ConnectTimeout=15','gpu04',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
            procs.append(proc)
            for name in ['docs_v0.jsonl','docs_events.jsonl']:
                proc.stdin.write(base64.b64encode((folder/'docs'/name).read_bytes())+b'\n')
            proc.stdin.flush()
            msg=next((s[6:] for s in proc.stdout if s.startswith(b'READY ')),None)
            if not msg:
                raise RuntimeError('Backend did not start')
            m=json.loads(msg)
            assert set(m['catalogs'])==cats and m['contract']==candidate.sha(folder/'SCHEMA_CONTRACT.json')
            if windowed:
                assert m['db_manifest']==candidate.sha(folder/'db_manifest.json') and m['dataset']==batch
                if spec:
                    assert m['service_sha']==spec['service_sha'] and m['sql_timeout']==spec['timeout']
            print(mode,m['path'],m['pid'],len(cats),flush=True)
            info[mode]=m
        save(root/'endpoints.json',info)
        start_time=time.monotonic()
        while not (root/'stop-tools').exists() and time.monotonic()-start_time<5*3600:
            if any(p.poll() is not None for p in procs):
                raise RuntimeError('Backend SSH lost')
            time.sleep(2)
    finally:
        for p in procs:
            with contextlib.suppress(OSError):
                p.stdin.close()
        for p in procs:
            p.wait(timeout=60)

def connect(root,folder,mode):
    spec=policy_source(root)
    batch=spec['dataset'] if spec else root.name
    info=read(root/'endpoints.json')[mode]
    api=Tools(folder,scale=mode=='scale',isolated=(info['path'],info['port']))
    manifest=root/'candidate/db_manifest.json'
    if manifest.exists() and (api.status.get('db_manifest')!=candidate.sha(manifest)
                              or api.status.get('dataset')!=batch
                              or (spec and (api.status.get('profile')!=root.name or api.status.get('sql_timeout')!=spec['timeout']
                                  or api.status.get('service_sha')!=spec['service_sha']))):
        api.close()
        raise TransportError('Wrong business snapshots')
    if api.status['snapshots']!=(2 if spec and root.name=='heavy' else 9) or (mode=='scale' and api.status.get('background')!=90910):
        api.close()
        raise TransportError('Wrong backend')
    return api

def verify(root,mode,calls):
    path=read(root/'endpoints.json')[mode]['path']
    if not re.fullmatch(BASE+'/check_[a-z0-9_]+',path):
        raise ValueError('Invalid log path')
    for retry in range(3):
        try:
            # A log read has no input. Do not let Windows OpenSSH wait for the
            # controller's inherited console handle when running in the background.
            payload=subprocess.check_output([*model.SSH,'-n','-o','ConnectTimeout=10','gpu04',
                        f'tail -n 10000 {path}/service.log'],stdin=subprocess.DEVNULL,timeout=35)
            break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            if retry==2:
                raise
            time.sleep(2)
    wanted={r['id']:(r['tool'],r['service_ms']) for r in calls}
    matched=[r for r in service_records(payload.splitlines()) if r['id'] in wanted]
    if len(wanted)!=len(calls) or len(matched)!=len(calls) or wanted!={r['id']:(r['tool'],r['service_ms']) for r in matched}:
        raise TransportError('Backend trace mismatch')
    return matched

if __name__=='__main__':
    root=Path(sys.argv[1]).resolve()
    if (root/'release.json').is_file():
        from . import release, policy_run
        release.verify(root)
        start(root,policy_run.load)
    else:
        start(root)
