"""Reconcile distinct XML page IDs at the two distinct research cutoffs."""
from land import *
import gzip
def run():
    counts={};missing=[]
    for i in range(1,37):
        f=P/'expansion'/f'p{i:02}.proof'
        x=json.loads(f.read_bytes())
        with gzip.open(f.with_suffix('.tsv.gz'),'rb') as src:
            unique=len({int(row.split(b'\t',1)[0]) for row in src})
        kept=x['counts']['pre_cutoff_pages']
        counts[x['job']]=dict(before_feb01=unique,before_mar08=kept)
        if kept!=unique:
            assert x['host']=='gpu05'
            missing.append(x['job'])
    assert missing==['p34','p36']
    code="""import sqlite3,json
from pathlib import Path
data=[]
for job in ('p34','p36'):
    f=Path('shards')/job/'index.sqlite'
    c=sqlite3.connect(f.resolve().as_uri()+'?immutable=1&mode=ro',uri=True)
    rows=c.execute("select page,min(ts),count(*) from revision group by page having min(ts)>='2025-02-01'").fetchall()
    assert len(rows)==1
    for page,stamp,n in rows:data.append(dict(job=job,page=page,first_available=stamp,revisions=n))
    c.close()
print(json.dumps(data))"""
    additions=json.loads(remote('gpu05','cd '+ROOT+' && nice -n 12 python3 -B -',input=code.encode(),stdout=subprocess.PIPE).stdout)
    assert len(additions)==2 and all('2025-02-01'<=r['first_available']<'2025-03-08' for r in additions)
    res=dict(before_feb01=sum(x['before_feb01'] for x in counts.values()),before_mar08=sum(x['before_mar08'] for x in counts.values()),
           first_seen_after_opening=additions,by_archive=counts)
    catalog=json.loads((R/'xml36_months15.json').read_bytes())
    assert res['before_feb01']==catalog['opening_ids']==res['before_mar08']-len(additions)
    js(R/'cutoff_counts.json',res);print(additions)
if __name__=='__main__':run()
