"""Create fresh invoice workloads beside the frozen source. Run on gpu04 only."""
import calendar
import hashlib
import json
from pathlib import Path
import resource
import shutil
import sqlite3
import sys
import time

HERE=Path(__file__).resolve().parent
PLAN=json.loads((HERE/'policy_plan.json').read_bytes())
OLD=HERE.parent/PLAN['parent']['batch']/'full'
SCOPE='date_key BETWEEN 20240101 AND 20240430'
LIMIT=PLAN['min_free_gib']*2**30


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def ro(p):
    return p.resolve().as_uri()+'?mode=ro&immutable=1'


def save(p,value):
    with p.open('x',encoding='utf-8') as f:
        json.dump(value,f,ensure_ascii=False,sort_keys=True,indent=1)


def start(path):
    assert __debug__ and not path.exists() and path.resolve().is_relative_to(HERE)
    assert shutil.disk_usage(HERE).free>LIMIT and sha(OLD/'db_manifest.json')==PLAN['parent']['db']
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,uri=True)
    db.execute("ATTACH DATABASE ? AS old",(ro(OLD/'db/base_v0.sqlite'),))
    db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA cache_size=-262144')
    db.execute('PRAGMA threads=1')
    return db


def months(db,tier,months):
    # Only the analytical window is replaced. Preserve all out-of-window rows.
    ddl=db.execute("select sql from old.sqlite_master where type='table' and name='fact_invoices'").fetchone()[0]
    db.execute(ddl)
    db.execute('insert into fact_invoices select * from old.fact_invoices where NOT '+SCOPE)
    n=tier*10**6
    assert tier in [*PLAN['tiers'],PLAN['backup']]
    db.execute('create temp table days(d integer primary key)')
    db.execute('create temp table seq(j integer primary key)')
    db.executemany('insert into days values(?)',[(j,)for j in range(1,32)])
    db.execute('WITH RECURSIVE x(j) AS (SELECT 0 UNION ALL SELECT j+1 FROM x WHERE j<?) INSERT INTO seq SELECT j FROM x',(n//29,))
    timings={}
    for month in months:
        daycount=calendar.monthrange(2024,month)[1]
        assert (n+daycount-1)//daycount<3000000
        start=time.perf_counter()
        # Interleave dates in the logical sequence. Lay out rows in increasing key order.
        db.execute(f"""WITH x AS (
            SELECT d,j,j*{daycount}+d-1 AS u,1+(j*13+d*7)%400 AS s
            FROM days CROSS JOIN seq WHERE d<={daycount} AND j*{daycount}+d-1<{n}
        ), y AS (
            SELECT *, (u*48271 + s*6967 + u*s*101 + {month*79+579})%2147483647 AS h FROM x
        ), z AS (
            SELECT *,1+(h/5)%9 AS qty,(50000+(h*73)%35000)/100.0 AS net FROM y
        )
        INSERT INTO fact_invoices
        SELECT 1000000000+{month}*100000000+d*3000000+j,20240000+{month}*100+d,
               '2024-05-15T00:00:00Z','volume_{month}',qty,net,net,net,0,0,
               round(net/qty,2),round(net*.71,2),
               CASE WHEN (h/53)%23<20 THEN 'CNY' WHEN (h/53)%23=20 THEN 'EUR'
                    WHEN (h/53)%23=21 THEN 'USD' ELSE 'HKD' END,
               'HV_{month}_'||u,1+(h/19)%400,1+(h/89)%400,s,1+(h/101)%400,
               CASE (h/17)%5 WHEN 0 THEN 'created' WHEN 1 THEN 'paid' WHEN 2 THEN 'shipped'
                    WHEN 3 THEN 'completed' ELSE 'cancelled' END,
               CASE WHEN h%113=0 THEN 1 ELSE 0 END FROM z""")
        assert db.execute('select changes()').fetchone()[0]==n
        db.commit()
        timings[str(month)]=time.perf_counter()-start
        print(time.strftime('%T'),tier,'month',month,round(timings[str(month)],1),flush=True)
    return timings


def indexes(db):
    start=time.perf_counter()
    entries=db.execute("select name,sql from old.sqlite_master where type='index' and tbl_name='fact_invoices' and sql is not null order by name").fetchall()
    assert len(entries)==6
    for name,ddl in entries:
        db.execute(ddl)
        print(time.strftime('%T'),name,round(time.perf_counter()-start,1),flush=True)
    db.execute('analyze main.fact_invoices')
    db.commit()
    return dict(seconds=time.perf_counter()-start,definitions=entries)


def check(db,m,n):
    low=20240001+m*100
    high=low+calendar.monthrange(2024,m)[1]-1
    days=db.execute("""SELECT date_key,count(*),sum(is_deleted),
          sum(currency_code<>'CNY'),
          sum(CASE WHEN is_deleted=0 AND currency_code='CNY' THEN 1 ELSE 0 END),
          sum(CASE WHEN is_deleted=0 AND currency_code='CNY' THEN cast(round(net_amount*100) as integer) ELSE 0 END),
          sum(CASE WHEN store_key BETWEEN 1 AND 400 AND customer_key BETWEEN 1 AND 400
              AND channel_key BETWEEN 1 AND 400 AND product_key BETWEEN 1 AND 400 THEN 0 ELSE 1 END)
          FROM fact_invoices WHERE date_key>=? AND date_key<=? GROUP BY date_key""",(low,high)).fetchall()
    assert [r[0]for r in days]==list(range(low,high+1))
    assert sum(x[1]for x in days)==n and all(x[2] and x[3] and not x[6]for x in days)
    truth=[[sum(x[4]for x in days),sum(x[5]for x in days)/100]]
    sql=PLAN['queries'][f'{m:02}']
    plan=db.execute('EXPLAIN QUERY PLAN '+sql).fetchall()
    assert any('idx_fact_invoices_date_key' in r[3]for r in plan)
    return dict(rows=truth,days=days,plan=plan,sql=sql,window=n)


def pilot(tier):
    begin=time.time()
    p=HERE/f'april{tier}.sqlite'
    db=start(p)
    times=months(db,tier,[4])
    index=indexes(db)
    data=check(db,4,tier*10**6)
    db.close()
    save(p.with_suffix('.json'),dict(data=data,tier=tier,bytes=p.stat().st_size,sha256=sha(p),build=times,
        script=sha(Path(__file__)),index=index,seconds=time.time()-begin,peak_rss_kib=resource.getrusage(0).ru_maxrss,
        available=shutil.disk_usage(HERE).free))
    print('READY',tier,flush=True)


if __name__=='__main__':
    for value in sys.argv[1:]:
        pilot(int(value))
