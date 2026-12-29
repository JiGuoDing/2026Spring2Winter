"""Check closed receipts across stages, independently recompute quotas, export only cell totals."""
import csv,io,hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parent/'results'
def get(name):return json.loads((R/(name+'.json')).read_bytes())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def check():
    lookup={'terminal108':'node_terminal','guard108':'node_guard','deltaDaily60':'node_dailyslice',
            'aligned108':'node_aligned','strata108':'node_strata','ownership108':'node_ownership'}
    for key,f in lookup.items():
        r=get(key)['report']
        assert r['inputs']['script']==sha(R.parent/(f+'.py')) and r['sample_drawn'] is False
    t,g,d,a,s,o=[get(k)['report'] for k in lookup]
    assert g['inputs']['resolver']==sha(R.parent/'guard_rules.py')
    assert a['inputs']['ruled']==g['sha256'] and a['inputs']['delta']==t['delta'] and a['inputs']['subset']==d['sha256']
    assert s['inputs']['aligned']==a['sha256']==o['inputs']['aligned'] and o['inputs']['strata']==s['sha256']
    assert len(d['inputs']['days'])==d['days']==60 and sum(t['review'].values())==sum(a['counts'].values())==4994
    assert sum(g['decisions'].values())==1163
    assert a['counts']['unresolved']==t['review']['unresolved']-g['decisions']['candidate']-g['decisions']['outside']
    assert a['counts']['outside']==t['review']['outside']+g['decisions']['outside']
    assert a['rows']==a['previous']-a['removed']+a['restored']==s['rows']==sum(a['quality'].values())==sum(a['bodies'].values())
    assert sum(x[2] for x in s['quality'])==sum(x[2] for x in a['by_band'])==a['traffic'][0]
    assert sum(s['source'].values())==a['rows']
    assert o['revision_owner_flags']+o['unknown_without_hit']==s['age'][-1][1]
    rows=s['preview']
    assert len(set(tuple(r[:3]) for r in rows))==len(rows)==s['groups']
    assert sum(r[3] for r in rows)==a['rows'] and sum(r[4] for r in rows)==a['bodies']['text_checked']
    assert sum(r[-1] for r in rows)==1000000
    allocation=[divmod(r[3]*(1000000-len(rows)),a['rows']) for r in rows]
    winners=set(sorted(range(len(rows)),key=lambda i:(-allocation[i][1],i))[:1000000-len(rows)-sum(q for q,_ in allocation)])
    assert all(r[7]==1+allocation[i][0]+int(i in winners) and r[7]<=r[3] for i,r in enumerate(rows))
    table=io.StringIO()
    w=csv.writer(table)
    w.writerow(['距期初的修订时间','正文长度','60日访问量','候选页','期初正文已对照','热度口径敏感页','页号访问量','试算名额'])
    for age,size,heat,*v in rows:
        w.writerow([dict(zip(['01_le1','02_1to7','03_7to30','04_30to90','05_gt90','unknown'],
         ['不超过1天','超过1至7天','超过7至30天','超过30至90天','超过90天','待核日期']))[age],
         ['小于4 KiB','4至不足64 KiB','至少64 KiB'][size-1],
         {-1:'未分档',0:'0',1:'1至59',2:'60至599',3:'600至5999',4:'至少6000'}[heat],*v])
    output=R/'strata108_preview.csv'
    payload=table.getvalue().encode('utf-8-sig')
    if not output.exists():
        with output.open('xb') as f:f.write(payload)
    assert output.read_bytes()==payload
    print('PASS: inputs, decisions, traffic, ownership, allocation, CSV',len(rows),a['rows'],sum(r[7] for r in rows))
if __name__=='__main__':check()
