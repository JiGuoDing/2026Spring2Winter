"""Count repeated normalized observation keys without dropping or reweighting rows."""
from base import *
import time
def check(path):
    root=P/'view_keys'
    root.mkdir(exist_ok=True)
    meta=json.loads(path.read_bytes())
    key=path.stem
    output=root/path.name
    if output.exists():
        prev=json.loads(output.read_bytes())
        assert prev['input_sha256']==meta['sha256']
        return prev
    ensure_space(140)
    c=db(threads=1,limit='480MB')
    data=path.with_suffix('.parquet')
    assert meta['bytes']==data.stat().st_size
    c.execute(f"create view v as select * from read_parquet('{data.as_posix()}')")
    # Hashes are only a candidate filter. Distinct keys with the same hash remain distinct.
    c.execute("""create temp table possible as select hash(title,page_id,client) as h
              from v group by 1 having count(*)>1""")
    candidate=c.execute('select count(*) from possible').fetchone()[0]
    if candidate:
        repeated,extra,visits=c.execute("""select count(*),coalesce(sum(n-1),0),coalesce(sum(volume),0)
         from (select title,page_id,client,count(*) n,sum(visits) volume
              from v semi join possible on hash(title,page_id,client)=h
              group by 1,2,3 having count(*)>1)""").fetchone()
    else:repeated=extra=visits=0
    c.close()
    result=dict(day=key,input_sha256=meta['sha256'],rows=meta['rows'],candidate_hashes=candidate,
                repeated_keys=repeated,extra_rows=extra,visits_under_repeated_keys=visits)
    js(output,result)
    print(now(),result,flush=True)
    return result
def run():
    while True:
        paths=sorted((P/'views').glob('*.json'),key=lambda p:(p.stem!='20250221',p.stem))
        checked=[check(p) for p in paths]
        if checked:save(R/'traffic_keys.csv',sorted(checked,key=lambda x:x['day']))
        if len(paths)==97 or '--once' in sys.argv:break
        if (P/'logs/views2.err').exists() and (P/'logs/views2.err').stat().st_size:raise RuntimeError('check views2.err')
        time.sleep(140)
if __name__=='__main__':run()
