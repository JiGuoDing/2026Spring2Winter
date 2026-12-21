"""On gpu04: new read-only calibration slice. No writes to either source snapshot."""
import calendar
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def build(folder,source):
    assert shutil.disk_usage(folder).free > 30*1024**3
    file=folder/'invoice_window.sqlite'
    assert not file.exists()
    con=sqlite3.connect(file,uri=True)
    con.execute("ATTACH DATABASE ? AS old",(source.resolve().as_uri()+"?mode=ro&immutable=1",))
    con.execute('PRAGMA temp_store=MEMORY')
    con.execute('PRAGMA cache_size=-262144')
    tables=['dim_date','dim_store','dim_product','dim_customer','dim_channel','fact_invoices']
    keep={}
    for t in tables:
        ddl=con.execute("SELECT sql FROM old.sqlite_master WHERE type='table' AND name=?",(t,)).fetchone()[0]
        con.execute(ddl)
        if t!='fact_invoices':
            keep[t]=con.execute(f'INSERT INTO "{t}" SELECT * FROM old."{t}"').rowcount
    # Preserve the 120,130 out-of-window rows using two range searches.
    for predicate in ['date_key<20240101','date_key>20240430']:
        con.execute('INSERT INTO fact_invoices SELECT * FROM old.fact_invoices INDEXED BY idx_fact_invoices_date_key WHERE '+predicate)
    keep['outside']=con.execute('SELECT COUNT(*) FROM fact_invoices').fetchone()[0]
    assert keep['outside']==120130
    monthly=3200000
    for month in range(1,5):
        n=0
        days=calendar.monthrange(2024,month)[1]
        for day in range(1,days+1):
            first=1000000000+month*100000000+day*3000000
            count=(monthly+days-day)//days
            cur=con.execute('''INSERT INTO fact_invoices SELECT * FROM old.fact_invoices
                WHERE invoices_id>=? AND invoices_id<? AND date_key=?''',
                (first,first+count,20240000+month*100+day))
            assert cur.rowcount==count
            n+=count
        assert n==monthly
        keep[f'month_{month}']=n
        con.commit()
        print('copied',month,n,flush=True)
    indices=[]
    for t in tables:
        for idx,ddl in con.execute("""SELECT name,sql FROM old.sqlite_master
                  WHERE type='index' AND tbl_name=? AND sql IS NOT NULL""",(t,)).fetchall():
            con.execute(ddl)
            indices.append(idx)
    con.execute('ANALYZE main')
    con.commit()
    assert con.execute('PRAGMA main.quick_check').fetchall()==[('ok',)]
    assert not con.execute('PRAGMA main.foreign_key_check').fetchall()
    assert con.execute("SELECT count(*) FROM main.sqlite_master WHERE type='index' AND tbl_name='fact_invoices' AND sql IS NOT NULL").fetchone()==(6,)
    con.close()
    return file,dict(table_rows=keep,indexes=indices,bytes=file.stat().st_size,sha256=sha(file))


def serve():
    os.umask(0o077)
    root=Path('/data1/jgd/workplace')
    parent=root/'exp3_policy_20261220_113144'
    source=parent/'full/db/base_v0.sqlite'
    job=json.loads(sys.stdin.buffer.readline())
    assert sha(source)==job['sha']['heavy']
    app=root/'agent_scale_20261216/app/darp_eval/exp3_multiscene'
    sys.path[:0]=[str(parent),str(app)]
    import exp3_engine as eng
    from gpu04_service import Handler,Tools
    assert sha(Path(eng.executor.__file__))==job['source']['executor.py']
    assert sha(parent/'gpu04_service.py')==job['source']['gpu04_service.py']
    folder=Path(tempfile.mkdtemp(prefix='check_',dir=root))
    print('building',folder,flush=True)
    file,stats=build(folder,source)
    con=eng.executor.open_readonly(str(file))
    assert con.execute('PRAGMA query_only').fetchone()==(1,)
    plans={}
    allowed=set()
    for j in job['sql']:
        if j['invoice']:
            stmt,err=eng.executor.analyze(j['sql'])
            assert err is None
            plans[j['key']]=con.execute('EXPLAIN QUERY PLAN '+stmt).fetchall()
            allowed.add((j['sql'],j['permission']))
    con.close()
    class Tool(Tools):
        def __init__(self):
            self.snapshots={'window':file}
            self.sql_timeout=float('inf')
        def dispatch(self,name,params):
            if name=='health':
                return dict(snapshots=1,timeout=None,sha256=stats['sha256'])
            if name!='sql' or (params['sql'],params['permission']) not in allowed:
                raise ValueError('Only the ten invoice templates are available')
            return super().dispatch(name,params)
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        server.tools=Tool()
        server.auth='Bearer '+secrets.token_hex(32)
        auth=folder/'service.auth'
        auth.write_text(server.auth+'\n')
        print('READY '+json.dumps(dict(path=str(folder),port=server.server_port,pid=os.getpid(),
                     plans=plans,parent=job['sha']['heavy'],stats=stats)),flush=True)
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
