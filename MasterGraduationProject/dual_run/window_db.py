"""Remote SQLite data builder for the windowed workload. Only creates fresh files."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import shutil
import sys
import time
import calendar

HERE=Path(__file__).resolve().parent
APP=Path('/data1/jgd/workplace/agent_scale_20261216/app/darp_eval/exp3_multiscene')
OLD=APP/'db/base_v0.sqlite'
SIZES=(1,10,50)
PILOT={'orders':250,'refunds':25,'tickets':50,'invoices':100,'sales_daily':150,'deliveries':125}
EXTRA={'returns':25,'shipments':125,'supplier_orders':50,'inventory_snapshot':150}
STATUS={'orders':('created','paid','shipped','completed','cancelled'),
        'refunds':('approved','received','restocked','completed'),
        'returns':('received','restocked','approved','rejected'),
        'tickets':('open','closed','resolved','in_progress'),
        'supplier_orders':('pending','received','inspected','rejected','completed'),
        'inventory_snapshot':('reserved','on_hand','expired','damaged','active')}


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def save(p,obj):
    with p.open('x',encoding='utf8') as fp:
        json.dump(obj,fp,sort_keys=True,ensure_ascii=False,indent=1,allow_nan=False)


def ro(p):
    return p.resolve().as_uri()+'?mode=ro&immutable=1'


def fresh(p):
    if not p.resolve().is_relative_to(HERE) or p.exists():
        raise ValueError('New batch path required: '+str(p))
    p.parent.mkdir(exist_ok=True,parents=True)
    return p


def start(p):
    db=sqlite3.connect(p,uri=True)
    db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA cache_size=-262144')
    db.execute('attach database ? as old',(ro(OLD),))
    return db


def generate(db,name,units,m,n):
    # Stable 100k-order sub-cohorts, 400 shops. Refund IDs refer to distinct
    # orders in the same shop, currency, date and cohort. Amounts start in cents.
    days=calendar.monthrange(2024,m)[1]
    count=units*n
    special={101:64,102:55,103:45,104:35,105:30}
    # Per 100,000 orders, 104 other shops have 24 rather than 25 refunds.
    quotas={s:(special.get(s,24 if s<=100 or 106<=s<=109 else 25)
               if name=='refunds' else units) for s in range(1,401)}
    assert sum(quotas.values())==400*units
    db.execute('CREATE TEMP TABLE quota(s INTEGER PRIMARY KEY,lim INTEGER,rg INTEGER)')
    db.executemany('insert into quota values(?,?,?)',[(s,q*n,1+(s-1)%8) for s,q in quotas.items()])
    db.execute('create temp table ix(j INTEGER PRIMARY KEY)')
    db.executemany('insert into ix values(?)',[(j,) for j in range(max(quotas.values())*n)])
    key='(j/(lim/'+str(n)+'))*250 + (j%(lim/'+str(n)+'))' if name=='refunds' else 'j'
    # Consistent order/credit date and keys. Other monthly series have independent identifiers.
    offset=0 if name in ('orders','refunds') else list({**PILOT,**EXTRA}).index(name)*193
    positions={'orders':'ORD','refunds':'ORD'}
    prefix=positions.get(name,name.upper())
    states=STATUS.get(name,STATUS['orders'])
    status='CASE (h/17)%'+str(len(states))+' '+ ' '.join(f"WHEN {i} THEN '{s}'" for i,s in enumerate(states))+' END'
    if name=='deliveries':
        status="""CASE WHEN (j*37+s*13)%100 < (52-5*rg)
                  THEN CASE WHEN j%3=0 THEN 'cancelled' ELSE 'created' END
                  ELSE CASE WHEN j%4=0 THEN 'shipped' ELSE 'completed' END END"""
    product='1+((j/'+str(days)+'+s*19)%400)' if name in ('inventory_snapshot','sales_daily') else '1+(h/89)%400'
    # Day cycles and product cycles define an injective (store,day,product) key for snapshots.
    date=f'2024{m:02}01+((k*{7 if days!=28 else 5}+s*13)%{days})'
    seq=m*200000000+200000000
    # Each day's rows arrive together. Preserve the normal secondary indexes.
    db.execute(f"""WITH q AS (
        SELECT s,j,rg,{key} AS k FROM quota CROSS JOIN ix WHERE j<lim
    ), t AS (
        SELECT *,((k*48271 + s*6967 + k*s*101 + {offset+79*m})%2147483647) h,
               {date} AS d FROM q
    ), fact AS (
        SELECT *,1+(h/5)%9 qty, (50000+(h*73)%35000)/100.0 net FROM t
    )
    INSERT INTO fact_{name}
    SELECT {seq} + (d%100)*6000000 + j*400+s,d,'2024-05-15T00:00:00Z','window_{m}',qty,
           net,net,net,0,0,round(net/qty,2),round(net*.71,2),
           CASE WHEN (h/53)%23<20 THEN 'CNY' WHEN (h/53)%23=20 THEN 'EUR'
                WHEN (h/53)%23=21 THEN 'USD' ELSE 'HKD' END,
           '{prefix}_{m}_'||(k*400+s),1+(h/19)%400,{product},s,1+(h/101)%400,
           {status},CASE WHEN h%113=0 THEN 1 ELSE 0 END FROM fact ORDER BY d,j,s""")
    actual=db.execute('select changes()').fetchone()[0]
    assert actual==400*count,(actual,name)
    db.execute('drop table temp.ix')
    db.execute('drop table temp.quota')
    return actual


def table(db,name,units,n,months):
    started=time.time()
    t='fact_'+name
    ddl=db.execute('select sql from old.sqlite_master where type="table" and name=?',(t,)).fetchone()[0]
    db.execute(ddl)
    db.execute(f'insert into {t} select * from old.{t} where date_key not between ? and ?',
               (20240001+100*months[0],20240031+100*months[-1]))
    total=sum(generate(db,name,units,m,n) for m in months)
    indices=[v[0] for v in db.execute('select sql from old.sqlite_master where type="index" and tbl_name=? and sql is not null',(t,))]
    for ddl in indices:
        db.execute(ddl)
    db.execute('analyze '+t)
    db.commit()
    print(time.strftime('%T'),n,t,total,len(indices),round(time.time()-started,1),flush=True)
    return total


def pilot(n):
    assert n in SIZES and shutil.disk_usage(HERE).free>60*2**30
    p=fresh(HERE/f'pilot{n}.sqlite')
    db=start(p)
    db.execute(db.execute("select sql from old.sqlite_master where name='dim_store'").fetchone()[0])
    db.execute('insert into dim_store select * from old.dim_store')
    for (ddl,) in db.execute("select sql from old.sqlite_master where tbl_name='dim_store' and type='index' and sql is not null").fetchall():
        db.execute(ddl)
    db.execute('analyze dim_store')
    counts={name:table(db,name,u,n,[4]) for name,u in PILOT.items()}
    db.close()
    save(p.with_suffix('.json'),dict(counts=counts,bytes=p.stat().st_size,sha256=sha(p),builder=sha(Path(__file__))))
    print('READY',p.name,p.stat().st_size,flush=True)


if __name__=='__main__':
    pilot(int(sys.argv[1]))
