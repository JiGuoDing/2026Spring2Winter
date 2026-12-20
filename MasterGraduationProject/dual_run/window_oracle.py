"""Read-only snapshot oracle. Only frozen templates, never model SQL."""
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from decimal import Decimal,ROUND_HALF_UP
from pathlib import Path
import json
import sqlite3
import sys
import time
from window_db import HERE,OLD,ro,save,sha

APRIL='date_key BETWEEN 20240401 AND 20240430'
VALID="is_deleted=0 AND currency_code='CNY'"
CENTS='CAST(round(net_amount*100) AS INTEGER)'


def rank(db,store):
    if store:
        cond=APRIL+' AND '+VALID
        orders={s:(count,v) for s,count,v in db.execute(
            f'SELECT store_key,count(*),sum({CENTS}) FROM fact_orders WHERE {cond} GROUP BY store_key')}
        credits=dict(db.execute(f'SELECT store_key,sum({CENTS}) FROM fact_refunds WHERE {cond} GROUP BY store_key'))
        totals={s:(credits.get(s,0),v) for s,(count,v) in orders.items() if count>=30}
    else:
        areas=dict(db.execute('select store_id,region_code from dim_store'))
        m=defaultdict(Counter)
        for s,state,cnt in db.execute(f'SELECT store_key,status_code,count(*) FROM fact_deliveries WHERE {APRIL} AND is_deleted=0 GROUP BY store_key,status_code'):
            m[areas[s]][state]+=cnt
        totals={area:(v['cancelled']+v['created'],sum(v.values())) for area,v in m.items() if sum(v.values())>=50}
    assert len(totals)>=4 and all(0<=a<b for a,b in totals.values())
    ratios=[[k,float((Decimal(a)/b).quantize(Decimal('0.000001'),rounding=ROUND_HALF_UP))] for k,(a,b) in totals.items()]
    ratios.sort(key=lambda x:(-x[1],x[0]))
    return ratios[:3],dict(eligible=len(ratios),third_fourth_gap=ratios[2][1]-ratios[3][1],top4=ratios[:4])


def check_one(db,key):
    if key in ('sql_store_rank','sql_region_rank'):
        return rank(db,key=='sql_store_rank')
    if key in ('sql_t5_ship_exc','sql_del_RG02_check'):
        name='shipments' if key=='sql_t5_ship_exc' else 'deliveries'
        cond='' if name=='shipments' else " AND store_key IN (SELECT store_id FROM dim_store WHERE region_code='RG02')"
        counts=Counter()
        for code,num in db.execute(f'SELECT status_code,count(*) FROM fact_{name} WHERE {APRIL} AND is_deleted=0 {cond} GROUP BY date_key,status_code'):
            counts[code]+=num
        return [[k,v]for k,v in sorted(counts.items())],{}
    amount=True
    start,end=20240401,20240430
    extra=VALID
    if key.startswith('sql_inv_2024-'):
        name='invoices'
        start=20240001+100*int(key[-2:])
        end=start+30
    elif key in ('sql_sales','sql_t5_sales'):
        name='sales_daily'
    elif key in ('sql_inv','sql_t5_inv'):
        name='inventory_snapshot'
        amount=False
    elif key in ('sql_refunds','sql_t5_refund','sql_refund_7d','sql_refund_30d','sql_refund_all_caliber'):
        name='refunds'
        if key in ('sql_refund_7d','sql_refund_all_caliber'):
            start=20240424
    elif key.startswith('sql_returns_'):
        name='returns'
        start=20240101
    elif key.startswith(('sql_tickets_','sql_shipments_')):
        name=key.split('_')[1]
        amount=name=='tickets'
        extra='is_deleted=0 AND store_key='+str(int(key.split('_')[-1]))
    elif key.startswith(('sql_sup_RG','sql_inv_RG')):
        amount=key.startswith('sql_sup')
        name='supplier_orders' if amount else 'inventory_snapshot'
        area=key.split('_')[-1]
        extra=f"is_deleted=0 AND store_key IN (SELECT store_id FROM dim_store WHERE region_code='{area}')"
    elif key=='sql_costs_2024_04':
        name='costs'
    elif key=='sql_payments_base':
        name='payments'
    elif key=='sql_contracts_pending':
        name='contracts'
        extra="is_deleted=0 AND status_code='pending'"
    elif key=='sql_payments_cancel':
        name='payments'
        extra="is_deleted=0 AND status_code='cancelled'"
    else:
        raise ValueError(key)
    if key.endswith('_all_caliber'):
        extra='1=1'
    measure=CENTS if amount else 'quantity'
    query=f'SELECT count(*),sum({measure}) FROM fact_{name} WHERE date_key>={start} AND date_key<={end} AND {extra} GROUP BY date_key'
    days=list(db.execute(query))
    return [[sum(n for n,v in days),round(sum(v for n,v in days)/(100 if amount else 1),2)]],{'day_groups':len(days)}


def examine(task):
    folder,snapshot,steps,expected_sha=task
    p=folder/snapshot
    assert sha(p)==expected_sha
    db=sqlite3.connect(ro(p),uri=True)
    db.execute('PRAGMA cache_size=-98304')
    results={}
    for key,sql in steps.items():
        assert sql.lstrip().upper().startswith(('SELECT','WITH'))
        cur=db.execute(sql)
        columns=[c[0] for c in cur.description]
        values=[list(r)for r in cur]
        independent,details=check_one(db,key)
        assert values==independent and values and all(all(c is not None for c in row) for row in values),(key,values,independent)
        results[key]=dict(sql=sql,columns=columns,rows=values,independent=independent,details=details,
                        plan=[x[3]for x in db.execute('EXPLAIN QUERY PLAN '+sql)])
    negative={}
    if snapshot=='db/base_v0.sqlite':
        for key in ('sql_returns_all_caliber','sql_refund_all_caliber'):
            for label,cond in [('deleted','is_deleted=0'),('currency',"currency_code='CNY'")]:
                bad=[list(r)for r in db.execute(steps[key]+' AND '+cond)]
                assert bad!=results[key]['rows']
                negative[key+'_'+label]=bad
        cnt=db.execute(f"select count(*) from (select store_key,product_key,date_key from fact_inventory_snapshot where {APRIL} group by store_key,product_key,date_key having count(*)>1)").fetchone()[0]
        assert not cnt
        negative['duplicate_inventory']=cnt
    if 'sql_store_rank' in steps:
        # Each newly issued April refund links to one distinct order with a consistent scope.
        # Private, in-memory index for offline reconciliation only. The live files remain immutable.
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('CREATE TEMP TABLE origin(order_no TEXT PRIMARY KEY,store_key,product_key,currency_code,date_key,net_amount) WITHOUT ROWID')
        db.execute(f'INSERT INTO origin SELECT order_no,store_key,product_key,currency_code,date_key,net_amount FROM fact_orders WHERE {APRIL}')
        counts=db.execute("""SELECT COUNT(*),COUNT(DISTINCT r.order_no),COUNT(o.order_no)
        FROM fact_refunds r LEFT JOIN temp.origin o ON o.order_no=r.order_no AND r.store_key=o.store_key
        AND r.product_key=o.product_key AND r.currency_code=o.currency_code AND r.date_key>=o.date_key
        AND r.net_amount<=o.net_amount WHERE r.date_key BETWEEN 20240401 AND 20240430""").fetchone()
        assert len(set(counts))==1,counts
        negative['refund_links']=counts
    db.close()
    print(time.strftime('%T'),snapshot,len(results),'checked',flush=True)
    return snapshot,dict(sha256=expected_sha,results=results,checks=negative)


def oracle(folder):
    templates=json.loads((HERE/'templates.json').read_bytes())
    manifest=json.loads((folder/'db_manifest.json').read_bytes())
    jobs=defaultdict(dict)
    positions=0
    for e,states in templates.items():
        for when,part in states.items():
            steps=jobs[part['snapshot']]
            for k,s in part['queries'].items():
                assert k not in steps or steps[k]==s
                steps[k]=s
                positions+=1
        # Old-graph verification on a new snapshot may request a retired branch.
        for k,s in states['base']['queries'].items():
            jobs[states['target']['snapshot']].setdefault(k,s)
    assert positions==176
    with ProcessPoolExecutor(max_workers=3) as pool:
        results=dict(pool.map(examine,[(folder,k,q,manifest['snapshots'][k]['sha256']) for k,q in jobs.items()]))
    save(folder/'oracle.json',dict(positions=positions,templates=sha(HERE/'templates.json'),
        sql_manifest=sha(folder/'db_manifest.json'),program=sha(Path(__file__)),snapshots=results))


if __name__=='__main__':
    oracle(HERE/sys.argv[1])
