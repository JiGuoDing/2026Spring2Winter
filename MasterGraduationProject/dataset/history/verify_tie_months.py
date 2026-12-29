"""Compare the same-second XML paths to events from the actual revision month, including pre-December."""
from body_checkpoint import *
from collections import defaultdict
import gzip
def run():
    prior=load_json(R/'tie_increment276.json')
    routes=load_json(R/'catalog_xml276_months18.json')['routes']
    cohorts=defaultdict(dict)
    for case in prior['cases']:
        pid=case['page_id']
        route,=[r for r in routes if r['lo']<=pid<=r['hi']]
        name=route['directory'].split('/')[-1]
        f=home/(name+'.tsv.gz')
        assert sha(f)==prior['input_hashes'][name[1:]]
        with gzip.open(f,'rt',encoding='ascii') as s:records=[x.rstrip('\n').split('\t') for x in s if x.startswith(str(pid)+'\t')]
        assert len(records)==case['revisions'] and case['terminal_matches'] and case['content_ok']
        assert {int(r[1]) for r in records}==set(case['ordered'])
        cohorts[records[0][2][:7]][pid]=records
    c=db(threads=1,limit='150MB')
    details=[]
    hashes={}
    for month,subset in sorted(cohorts.items()):
        path=P/('earlier' if month<'2024-12' else 'events')/(month+'.parquet')
        hashes[month]=sha(path)
        if month<'2024-12':assert hashes[month]==load_json(path.with_suffix('.json'))['parquet_sha256']
        ids=','.join(map(str,subset))
        data=c.execute(f"""select page_id,rev,coalesce(parent,0),nbytes,content_hash,strftime(ts,'%Y-%m-%d %H:%M:%S'),entity,action
           from read_parquet(?) where page_id in ({ids})""",[str(path)]).fetchall()
        for pid,batch in subset.items():
            ts=batch[0][2]
            local=[r for r in data if r[0]==pid and r[5]==ts]
            good={(int(v),int(par),int(nb),h) for _,v,t,par,nb,qual,h,k in batch}
            found={r[1:5] for r in local if r[6]=='revision'}
            details.append(dict(page_id=pid,ts=ts,all_signatures=good==found,operations=sorted(r[7] for r in local if r[6]=='page')))
        print(month,len(subset),flush=True)
    assert len(details)==len(prior['cases'])
    result=dict(source=sha(R/'tie_increment276.json'),months=hashes,rows=details,matched=sum(x['all_signatures'] for x in details),
       draw_allowed=False,used_for_selection=False)
    pin=R/'tie_months276.json'
    if not pin.exists():js(pin,result)
    assert load_json(pin)==result
    print(result['matched'])
if __name__=='__main__':run()
