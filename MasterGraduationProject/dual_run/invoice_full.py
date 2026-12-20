"""Build two new, self-contained snapshots. Supplied SQLite files are never mutated."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import marshal
from pathlib import Path
import resource
import shutil
import sqlite3
import sys
import time
from invoice_data import HERE,OLD,PLAN,LIMIT,sha,ro,save,start,months,indexes,check

DIR=HERE/'full'
BASE='db/base_v0.sqlite'
TARGET='db/events/E16.sqlite'
OLD_MAN=json.loads((OLD/'db_manifest.json').read_bytes())
FIELDS="type in ('table','index') and name not like 'sqlite_%'"


def build(p,tier):
    assert sha(OLD/BASE)==OLD_MAN['snapshots'][BASE]['sha256']
    db=start(p)
    hist={}
    history=time.perf_counter()
    for name,ddl in db.execute("select name,sql from old.sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        if name=='fact_invoices':
            continue
        db.execute(ddl)
        cur=db.execute(f'insert into "{name}" select * from old."{name}"')
        assert cur.rowcount==OLD_MAN['snapshots'][BASE]['tables'][name]['count']
        hist[name]=cur.rowcount
        for idx, in db.execute("select sql from old.sqlite_master where type='index' and tbl_name=? and sql is not null",(name,)).fetchall():
            db.execute(idx)
    assert len(hist)==59
    db.execute('analyze main')
    db.commit()
    elapsed=time.perf_counter()-history
    print(time.strftime('%T'),'preserved',len(hist),flush=True)
    times=months(db,tier,[1,2,3,4])
    ind=indexes(db)
    for a,b in [('main','old'),('old','main')]:
        assert not db.execute(f"select name,sql from {a}.sqlite_master where {FIELDS} except select name,sql from {b}.sqlite_master where {FIELDS}").fetchall()
    db.close()
    save(DIR/'generation.json',dict(months=times,other_tables_s=elapsed,preserved=hist,indices=ind,peak_kib=resource.getrusage(0).ru_maxrss))
    print(time.strftime('%T'),'base bytes',p.stat().st_size,flush=True)


def change(p):
    assert not p.exists()
    p.parent.mkdir(parents=True)
    shutil.copyfile(DIR/BASE,p)
    db=sqlite3.connect(p)
    with db:
        pk,amount=db.execute("""select invoices_id, net_amount from fact_invoices
         where date_key=20240401 and currency_code='CNY' and is_deleted=0 order by invoices_id limit 1""").fetchone()
        sql="""UPDATE fact_invoices SET net_amount=round(net_amount+49.5,2),
            updated_at='2024-05-15T06:00:00Z',etl_batch_id='volume_E16' WHERE invoices_id=?"""
        assert db.execute(sql,(pk,)).rowcount==1 and db.total_changes==1
    db.close()
    save(DIR/'change.json',dict(table='fact_invoices',partition='2024-04',key=pk,net_before=amount,delta_cents=4950,sql=sql))
    print(time.strftime('%T'),'target',pk,flush=True)


def verify_month(task):
    name,month,tier=task
    db=sqlite3.connect(ro(DIR/name),uri=True)
    db.execute('pragma cache_size=-65536')
    h=hashlib.sha256()
    first=1000000000+month*100000000
    cur=db.execute('select * from fact_invoices where invoices_id>=? and invoices_id<? order by invoices_id',(first,first+100000000))
    n=0
    while block:=cur.fetchmany(1024):
        h.update(marshal.dumps(block,2))
        n+=len(block)
    assert n==tier*10**6
    truth=check(db,month,n)
    db.close()
    print(time.strftime('%T'),'hashed',name,month,n,flush=True)
    return name,month,dict(count=n,sha256=h.hexdigest()),truth


def verify(task):
    name,tier,parts,independent=task
    p=DIR/name
    db=sqlite3.connect(ro(p),uri=True)
    db.execute('pragma cache_size=-131072')
    assert db.execute('pragma quick_check').fetchall()==[('ok',)]
    assert not db.execute('pragma foreign_key_check').fetchall()
    assert db.execute("select count(*) from sqlite_master where type='index' and sql is not null").fetchone()==(234,)
    assert all(s['count']==tier*10**6 for s in parts.values())
    # Separate per-day, integer-cent computation and reference execution.
    original=json.loads((OLD/'oracle.json').read_bytes())['snapshots'][TARGET]['results']
    out={}
    for key,x in original.items():
        sql=x['sql']
        cur=db.execute(sql)
        cols=[v[0]for v in cur.description]
        rows=[list(r)for r in cur]
        if key.startswith('sql_inv_'):
            m=str(int(key[-2:]))
            y=independent[m]
            assert y['sql']==sql
            truth=y['rows']
        else:
            truth=x['independent']
        assert cols==x['columns'] and rows==truth,(name,key,rows,truth)
        out[key]=dict(sql=sql,columns=cols,rows=rows,independent=truth)
    assert len(out)==7
    cnt=db.execute("select count(*) from fact_invoices").fetchone()[0]
    assert cnt==tier*4*10**6+OLD_MAN['snapshots'][BASE]['tables']['fact_invoices']['count']-3200000
    db.close()
    h=sha(p)
    meta=dict(sha256=h,bytes=p.stat().st_size,indexes=234,integrity='ok',partitions=parts,
              invoice_rows=cnt,all_rows=cnt+OLD_MAN['snapshots'][BASE]['rows']-OLD_MAN['snapshots'][BASE]['tables']['fact_invoices']['count'],
              verify_peak_kib=resource.getrusage(0).ru_maxrss)
    return name,meta,dict(sha256=h,results=out,months=independent)


def finish(tier):
    # Parallelize only untimed, read-only audits, never the measured requests.
    with ProcessPoolExecutor(max_workers=4) as pool:
        months=list(pool.map(verify_month,[(k,m,tier)for k in (BASE,TARGET)for m in range(1,5)]))
        jobs=[(k,tier,{f'2024-{m:02}':part for name,m,part,x in months if name==k},
               {str(m):x for name,m,part,x in months if name==k})for k in (BASE,TARGET)]
        rows=list(pool.map(verify,jobs))
    db={n:m for n,m,_ in rows}
    o={n:q for n,_,q in rows}
    for key,old in o[BASE]['results'].items():
        new=o[TARGET]['results'][key]
        if key=='sql_inv_2024-04':
            a,b=old['rows'][0],new['rows'][0]
            assert a[0]==b[0] and round((b[1]-a[1])*100)==4950
        else:
            assert old==new
    assert [k for k,v in db[BASE]['partitions'].items() if db[TARGET]['partitions'][k]!=v]==['2024-04']
    assert o[BASE]['results']['sql_inv_2024-04']['rows']==json.loads((HERE/f'april{tier}.json').read_bytes())['data']['rows']
    save(DIR/'db_manifest.json',dict(tier=tier,snapshots=db,parent=PLAN['parent'],generator=sha(HERE/'invoice_data.py'),
         verifier=sha(Path(__file__)),lock=sha(HERE/'invoice_lock.json'),free=shutil.disk_usage(HERE).free))
    save(DIR/'oracle.json',dict(snapshots=o,sql_manifest=sha(DIR/'db_manifest.json')))


if __name__=='__main__':
    lock=json.loads((HERE/'invoice_lock.json').read_bytes())
    tier=lock['selected']
    if tier==56:
        from invoice_extension import activate
        activate()
        assert lock['extension']==sha(HERE/'extension.json')
    assert lock['generator']==sha(HERE/'invoice_data.py') and lock['protocol']==sha(HERE/'policy_plan.json')
    assert lock['tested'][str(tier)]['eligible'] and tier in [*PLAN['tiers'],PLAN['backup']]
    assert __debug__ and not DIR.exists() and shutil.disk_usage(HERE).free>LIMIT
    started=time.time()
    build(DIR/BASE,tier)
    change(DIR/TARGET)
    finish(tier)
    print('COMPLETE',time.time()-started,flush=True)
