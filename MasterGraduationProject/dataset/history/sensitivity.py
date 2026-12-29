"""Compare nested structural windows without changing the original 15-month evidence cohort."""
from base import *
from population import S
from store_coverage import wait_file,read
def run():
    prev=read(R/'prefix_015.json')
    update=wait_file(R/'prefix_018.json')
    assert prev['cutoff']==update['cutoff'] and prev['prior_month_digests'].items()<=update['prior_month_digests'].items()
    delta=rows(R/'prefix_018_months.csv')
    assert len(delta)==18
    added=sum(int(r['candidate']) for r in delta if r['month']<prev['start'])
    retained=sum(int(r['candidate']) for r in delta if r['month']>=prev['start'])
    lost=prev['groups']['candidate']-retained
    assert lost>=0 and retained+added==update['groups']['candidate']
    c=db(threads=1,limit='160MB')
    inp=S/'prefix_018.parquet'
    # Re-evaluate the original missing cohort without counting ID hits as confirmed articles.
    first=S/'gap_015.parquet'
    counts=dict(c.execute("""select coalesce(f.flag,'absent'),count(*) from read_parquet(?) f
        right join (select page_id from read_parquet(?) where status in ('before_history','absent_inside_history')) g using(page_id)
        group by 1""",[inp.as_posix(),first.as_posix()]).fetchall())
    assert sum(counts.values())==179160
    fixed=read(R/'gap_015.json')
    report=dict(start=update['start'],prior_start=prev['start'],prior=prev['groups']['candidate'],
      retained=retained,withdrawn=lost,added=added,current=retained+added,
      previous_gap=179160,newly_aligned=sum(counts.values())-counts.get('absent',0),
      remaining=counts.get('absent',0),outcomes=counts,original_gap=fixed['original_ids'],
      selected=False,old_frame_sha256=prev['frame_sha256'],new_frame_sha256=update['frame_sha256'])
    c.close()
    js(R/'sensitivity.json',report);print(report)
if __name__=='__main__':run()
