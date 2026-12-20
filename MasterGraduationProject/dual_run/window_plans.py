"""Offline pilot diagnostics, never included in request timings."""
import json
import sqlite3
from window_db import HERE,OLD,ro,sha,save

sources={'sql_store_rank':['orders','refunds'],'sql_region_rank':['deliveries'],
    'sql_sales':['sales_daily'],'sql_inv_2024-04':['invoices'],'sql_tickets_101':['tickets'],
    'sql_refund_7d':['refunds']}


def inspect(n):
    p=HERE/f'pilot{n}.sqlite' if n else OLD
    db=sqlite3.connect(ro(p),uri=True)
    queries=json.loads((HERE/'queries.json').read_bytes())
    detail={}
    for key,s in queries.items():
        sql=s['sql']
        cur=db.execute(sql)
        rows=cur.fetchall()
        tables={}
        for table in sources[key]:
            when='date_key BETWEEN '+('20240424' if key=='sql_refund_7d' else '20240401')+' AND 20240430'
            cond=' AND is_deleted=0'
            if table=='tickets':
                cond+=' AND store_key=101'
            elif table!='deliveries':
                cond+=" AND currency_code='CNY'"
            def count(where):
                return db.execute('SELECT count(*) FROM fact_'+table+where).fetchone()[0]
            tables[table]=dict(total=count(''),window=count(' WHERE '+when),
                filtered=count(' WHERE '+when+cond),scan_rows=None,
                indexes=[v[0] for v in db.execute('SELECT sql FROM sqlite_master WHERE type="index" AND tbl_name=? ORDER BY name',('fact_'+table,))])
        detail[key]=dict(columns=[d[0]for d in cur.description],rows=rows,tables=tables,
            plan=db.execute('EXPLAIN QUERY PLAN '+sql).fetchall())
    db.close()
    result=dict(bytes=p.stat().st_size,sha256=sha(p),sqlite=sqlite3.sqlite_version,queries=detail)
    if n:
        meta=json.loads(p.with_suffix('.json').read_bytes())
        assert meta['sha256']==result['sha256']
        result.update(meta)
    print(n,result['bytes'],flush=True)
    return result


if __name__=='__main__':
    save(HERE/'pilot_plans.json',{str(n):inspect(n)for n in [0,1,10,20,50]})
