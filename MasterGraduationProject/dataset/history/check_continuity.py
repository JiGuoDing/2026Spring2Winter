"""Check restarted months and closed shards, including the independently recovered remote receipt."""
from body_checkpoint import verify,home,R,P,sha,now,js
import json
def read(p):return json.loads(p.read_bytes())
def check():
    latest=read(R/'latest_progress.json')
    assert latest['months']>=60
    prior=latest['observations'][57]['total_ids']
    months=[]
    for name,m in zip(['2020-03','2020-02'],latest['observations'][58:60]):
        assert m['month']==name and m['source']==read(P/'frame'/(name+'.json'))['sha256']==read(P/'earlier'/(name+'.json'))['sha256']
        assert prior==m['newer_ids'] and prior+m['added_ids']==m['total_ids'] and sum(m['classification'].values())==m['added_ids']
        assert sha(P/'latest'/(name+'.parquet'))==m['sha256']
        months.append(m)
        prior=m['total_ids']
    archives={}
    for i in range(133,142):
        a=verify(i)
        archives[a['job']]=dict(host=a['host'],manifest=a['receipt'],manifest_hash=a['proof_sha256'],local_hash=sha(home/(a['job']+'.proof')))
    assert archives['p139']['manifest_hash']==read(R/'p139_reattached.json')['proof_sha256']
    dest=R/'continuity_141.json'
    obj=dict(archives=archives,months=months,latest_ids=prior,months_continuous=60,baseline=132)
    if not dest.exists():js(dest,dict(utc=now(),**obj))
    assert all(read(dest)[k]==v for k,v in obj.items())
    print(prior,len(archives))
if __name__=='__main__':check()
