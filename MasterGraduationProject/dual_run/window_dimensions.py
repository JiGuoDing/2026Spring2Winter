"""Validate generated dimensions, uniqueness, and count declared partitions by physical table digest."""
from collections import Counter
import json
import sqlite3
import sys
from window_db import HERE,save,sha,ro,PILOT,EXTRA
from window_snapshots import SPECS,APRIL


def verify(folder):
    manifest=json.loads((folder/'db_manifest.json').read_bytes())
    parts={}
    counts={}
    for key,meta in manifest['snapshots'].items():
        db=sqlite3.connect(ro(folder/key),uri=True)
        regions=dict(db.execute('select store_id,region_code from dim_store'))
        assert len(regions)==400 and all(r=='RG%02d'%(1+(s-1)%8)for s,r in regions.items())
        counts[key]={}
        for name,spec in SPECS.items():
            digest=meta['tables'][name]['hash']
            if digest not in parts:
                c=Counter()
                if 'via_dim_table' in spec:
                    for s,n in db.execute(f'select store_key,count(*) from {name} group by store_key'):
                        c[regions[s]]+=n
                else:
                    for m,n in db.execute(f'select date_key/100,count(*) from {name} group by date_key/100'):
                        c[f'{m//100}-{m%100:02d}']+=n
                assert sum(c.values())==meta['tables'][name]['count']
                parts[digest]={k:c[k]for k in spec['partitions']}
            counts[key][name]=parts[digest]
        db.close()
    db=sqlite3.connect(ro(folder/'db/base_v0.sqlite'),uri=True)
    for t in ['customer','channel','store','product']:
        assert db.execute(f'SELECT count(*),min({t}_id),max({t}_id) from dim_{t}').fetchone()==(400,1,400)
    dates={x for x, in db.execute('select date_key from dim_date')}
    dims={}
    for name in {**PILOT,**EXTRA}:
        where='date_key BETWEEN 20240101 AND 20240430' if name in ('returns','invoices') else APRIL
        rows=db.execute(f"""select date_key, count(*), count(distinct status_code),
            sum(case when customer_key between 1 and 400 and channel_key between 1 and 400
            and product_key between 1 and 400 and store_key between 1 and 400 then 0 else 1 end),
            sum(is_deleted),sum(currency_code<>'CNY')
            from fact_{name} where {where} group by date_key""").fetchall()
        assert all(d in dates and states>1 and invalid==0 for d,n,states,invalid,deln,fx in rows),name
        assert len(rows)==(121 if name in ('returns','invoices') else 30),name
        assert all(sum(r[c] for r in rows)>0 for c in [4,5])
        dims[name]=dict(days=len(rows),total=sum(r[1]for r in rows),invalid=sum(r[3]for r in rows),
            deleted=sum(r[4]for r in rows),foreign_currency=sum(r[5]for r in rows))
    for table in ('sales_daily','inventory_snapshot'):
        assert not db.execute(f'select 1 from fact_{table} where {APRIL} group by store_key,product_key,date_key having count(*)>1 limit 1').fetchone()
    db.close()
    save(folder/'dimensions.json',dict(partition_counts=counts,windows=dims,manifest=sha(folder/'db_manifest.json')))


if __name__=='__main__':
    verify(HERE/sys.argv[1])
