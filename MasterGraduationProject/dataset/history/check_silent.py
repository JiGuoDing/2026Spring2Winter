"""Freeze preview IDs before consulting the independent February export. Do not filter on it."""
from base import *
from population import S
def read(p):return json.loads(p.read_bytes())
def run():
    preview=read(R/'silent_preview.json')
    p=S/'silent_preview.parquet'
    assert sha(p)==preview['sha256']
    feb=P/'roster';jan=P/'roster_jan23'
    def files(src,n):
        state=read(src/'progress.json')
        assert state['files']>=n
        return [(src/state['directory']/f'pages_{i:03}.parquet').as_posix() for i in range(n)]
    a,b=files(jan,8),files(feb,10)
    c=db(threads=1,limit='170MB')
    c.execute(f"""create temp table claims as select * from read_parquet('{p.as_posix()}') where result='corroborated';
          create temp table earlier as select page_id,title,ns,rev,nbytes,is_redirect,is_wikitext from read_parquet({a!r})
              semi join claims using(page_id);
          create temp table later as select page_id,title,ns,rev,nbytes,is_redirect,is_wikitext from read_parquet({b!r})
              semi join claims using(page_id)""")
    x=c.execute("""select count(*),count(*) filter(a.ns=0 and not a.is_redirect and a.is_wikitext and a.rev=o.rev
            and a.nbytes=o.nbytes and o.ts<'2023-11-01') from claims o join earlier a using(page_id)""").fetchone()
    assert x==(preview['outcomes']['corroborated'],)*2
    counts=dict(c.execute("""select case when b.page_id is null then 'unseen_in_february_prefix'
         when b.ns<>a.ns then 'namespace_change'
         when b.title is distinct from a.title then 'title_change'
         when b.is_redirect or not b.is_wikitext then 'type_change'
         when b.rev<>a.rev then 'revision_change'
         when b.nbytes<>a.nbytes then 'length_change'
         else 'all_compared_fields_agree' end reason,count(*)
         from earlier a left join later b using(page_id) group by 1""").fetchall())
    ages=c.execute("select min(ts),max(ts) from claims").fetchone()
    assert sum(counts.values())==x[0]
    c.close()
    info=dict(locked_sha256=preview['sha256'],rows=x[0],jan_parts=len(a),feb_parts=len(b),outcomes=counts,
            earliest=ages[0],latest=ages[1],source_verified=False,sampling_allowed=False)
    js(R/'silent_check.json',info);print(info)
if __name__=='__main__':run()
