"""Explain observed differences, keeping the February data outside the sampling inputs."""
from check_silent import *
def run():
    c=db(threads=1,limit='160MB')
    root=P/'roster'
    p=root/read(root/'progress.json')['directory']
    files=[(p/f'pages_{i:03}.parquet').as_posix() for i in range(10)]
    f=S/'silent_preview.parquet'
    assert sha(f)==read(R/'silent_check.json')['locked_sha256']
    c.execute(f"""create temp table diff as select a.page_id,a.rev prior,b.rev later,b.nbytes
        from read_parquet({files!r}) b join read_parquet('{f.as_posix()}') a using(page_id)
        where a.result='corroborated' and b.rev<>a.rev""")
    assert c.execute("select count(*) from diff").fetchone()[0]==2
    events=P/'events/2025-02.parquet'
    data=c.execute("""select d.page_id,d.prior,d.later,e.ts,e.parent,e.nbytes=d.nbytes
          from diff d left join read_parquet(?) e on e.page_id=d.page_id and e.rev=d.later
          and e.entity='revision' order by d.page_id""",[events.as_posix()]).fetchall()
    c.close()
    info=dict(page_changes=[dict(page_id=i,opening_revision=a,february_revision=b,ts=t,
        parent_revision=p,matches_opening_parent=a==p,length_matches=s) for i,a,b,t,p,s in data],
        diagnostic_only=True,source_verified=False,excluded_from_selection=True)
    js(R/'boundary_check.json',info);print(info)
if __name__=='__main__':run()
