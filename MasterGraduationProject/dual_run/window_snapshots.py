"""Assemble a new set of nine immutable, indexed snapshots after workload selection."""
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import marshal
from pathlib import Path
import shutil
import sqlite3
import sys
import time
from window_db import HERE,APP,EXTRA,PILOT,OLD,ro,sha,fresh,save,start,table

CONTRACT=json.loads((APP/'SCHEMA_CONTRACT.json').read_bytes())
SPECS=CONTRACT['version_model']['declared_partitioned_tables']
VIEWS=['E02','E03','E07','E08','E09','E10','E11','E16']
APRIL='date_key BETWEEN 20240401 AND 20240430'
CNY=APRIL+" AND currency_code='CNY' AND is_deleted=0"


def names(db):
    return [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def build(p,n):
    # Copy the calibrated facts and their indexes, never alter a pilot.
    shutil.copyfile(HERE/f'pilot{n}.sqlite',fresh(p))
    db=start(p)
    db.execute('drop table fact_invoices')
    table(db,'invoices',PILOT['invoices'],n,[1,2,3,4])
    for k,u in EXTRA.items():
        table(db,k,u,n,[1,2,3,4] if k=='returns' else [4])
    for name,ddl in db.execute("select name,sql from old.sqlite_master where type='table' and name not like 'sqlite_%'").fetchall():
        if name not in names(db):
            db.execute(ddl)
            db.execute(f'insert into "{name}" select * from old."{name}"')
            for (idx,) in db.execute("select sql from old.sqlite_master where type='index' and tbl_name=? and sql is not null",(name,)).fetchall():
                db.execute(idx)
    assert len(names(db))==60
    assert not db.execute("select name,sql from old.sqlite_master where type='index' except select name,sql from main.sqlite_master where type='index'").fetchall()
    db.execute('analyze main')
    db.commit()
    db.close()


def mutate(p,e):
    db=sqlite3.connect(p)
    db.execute('pragma cache_size=-131072')
    delta={}
    def update(name,assign,where,args=()):
        sql=f"UPDATE {name} SET {assign},updated_at='2024-05-15T06:00:00Z',etl_batch_id='window_{e}' WHERE {where}"
        cur=db.execute(sql,args)
        assert cur.rowcount>0,(sql,args)
        delta.setdefault(name,[]).append(dict(statement=sql,args=args,rows=cur.rowcount))
    def first(name,assign,where=CNY):
        pk=db.execute(f'pragma table_info({name})').fetchone()[1]
        row=db.execute(f'select min({pk}) from {name} where {where}').fetchone()[0]
        update(name,assign,f'{pk}=?',(row,))
    def credit(rate,shops):
        update('fact_refunds',f'net_amount=ROUND(net_amount*{rate},2)',CNY+f' AND store_key IN ({shops})')
    with db:
        if e=='E02':
            first('fact_refunds','net_amount=round(net_amount*.95,2)')
        elif e=='E03':
            for name in names(db):
                pk=db.execute(f'pragma table_info({name})').fetchone()[1]
                if name in ('fact_sales_daily','fact_refunds'):
                    first(name,'net_amount=round(net_amount*.98,2)')
                elif name=='fact_inventory_snapshot':
                    first(name,'quantity=quantity+1')
                else:
                    where=APRIL if name in SPECS else '1=1'
                    first(name,f'{pk}={pk}',where)
        elif e=='E07':
            credit(.99,'101')
        elif e in ('E08','E09'):
            credit(.28,'101' if e=='E08' else '101,102')
            if e=='E09':
                # New, distinct refunds on prior orders, no credit larger than the order.
                sql="""INSERT INTO fact_refunds SELECT 1800000000+orders_id-1000000000,
                       date_key,'2024-05-15T06:00:00Z','window_E09',quantity,amount,gross_amount,
                       net_amount,discount_amount,tax_amount,unit_price,cost_amount,currency_code,
                       order_no,customer_key,product_key,store_key,channel_key,'approved',is_deleted
                       FROM fact_orders WHERE store_key=105 AND date_key BETWEEN 20240401 AND 20240430
                       AND (CAST(substr(order_no,7) AS INTEGER)/400)%250 BETWEEN 30 AND 79"""
                count=db.execute(sql).rowcount
                assert count>0
                delta['fact_refunds'].append(dict(statement=sql,rows=count))
        elif e=='E10':
            first('fact_deliveries',"status_code='created'",APRIL+" AND store_key=105 AND is_deleted=0 AND status_code='completed'")
            update('fact_inventory_snapshot','quantity=quantity+1',APRIL+' AND store_key=105')
        elif e=='E11':
            update('fact_deliveries',"status_code='completed'",APRIL+" AND store_key IN (SELECT store_id FROM dim_store WHERE region_code='RG01') AND status_code='created'")
        elif e=='E16':
            first('fact_invoices','net_amount=round(net_amount+49.5,2)')
        else:
            raise ValueError(e)
    db.close()
    return delta


def stream(db,name,regions):
    # Version 2 of marshal has no inter-object references. Fixed-size ordered blocks.
    cols=[x[1] for x in db.execute(f'pragma table_info("{name}")')]
    cur=db.execute(f'SELECT * FROM "{name}" ORDER BY "{cols[0]}"')
    h=hashlib.sha256()
    spec=SPECS.get(name)
    parts={v:hashlib.sha256() for v in spec['partitions']} if spec else {}
    count=0
    while rows:=cur.fetchmany(1024):
        h.update(marshal.dumps(rows,2))
        count+=len(rows)
        if spec:
            ix=cols.index('store_key' if 'via_dim_table' in spec else 'date_key')
            for r in rows:
                if 'via_dim_table' in spec:
                    k=regions[r[ix]]
                else:
                    k=f'{r[ix]//10000:04}-{r[ix]//100%100:02}'
                if k in parts:
                    parts[k].update(marshal.dumps(r,2))
    return dict(count=count,hash=h.hexdigest(),partitions={k:v.hexdigest() for k,v in parts.items()})


def inspect(p):
    db=sqlite3.connect(ro(p),uri=True)
    db.execute('pragma cache_size=-98304')
    assert not db.execute('pragma foreign_key_check').fetchall()
    assert db.execute('pragma quick_check').fetchall()==[('ok',)]
    regions=dict(db.execute('select store_id,region_code from dim_store'))
    tables={t:stream(db,t,regions) for t in names(db)}
    ix=db.execute("select name,sql from sqlite_master where type='index' and sql is not null order by name").fetchall()
    db.close()
    print(time.strftime('%T'),'verified',p.name,flush=True)
    return dict(tables=tables,bytes=p.stat().st_size,sha256=sha(p),indexes=len(ix),integrity='ok',
                rows=sum(x['count'] for x in tables.values()))


def full(folder,n):
    p=folder/'db/base_v0.sqlite'
    paths=[p]
    assert shutil.disk_usage(HERE).free>500*2**30
    build(p,n)
    print(time.strftime('%T'),'base',p.stat().st_size,flush=True)
    save(folder/'index_inventory.json',sqlite3.connect(ro(p),uri=True).execute("select name,sql from sqlite_master where type='index' order by name").fetchall())
    for e in VIEWS:
        dest=fresh(folder/f'db/events/{e}.sqlite')
        shutil.copyfile(p,dest)
        save(folder/(e+'.json'),mutate(dest,e))
        paths.append(dest)
        print(time.strftime('%T'),'snapshot',e,flush=True)
    with ProcessPoolExecutor(max_workers=4) as pool:
        result={k.relative_to(folder).as_posix():v for k,v in zip(paths,pool.map(inspect,paths))}
    save(folder/'db_manifest.json',dict(n=n,snapshots=result,seed=20261220,
         sources={s:sha(HERE/s)for s in ('window_db.py','window_snapshots.py')}))
    print('SNAPSHOTS VERIFIED',flush=True)


if __name__=='__main__':
    folder=HERE/sys.argv[1]
    assert folder.resolve().parent==HERE and not folder.exists()
    choice=json.loads((HERE/'workload_lock.json').read_bytes())
    assert choice['selected'] and int(choice['selected'])>0
    full(folder,int(choice['selected']))
