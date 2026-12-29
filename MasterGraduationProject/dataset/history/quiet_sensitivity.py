"""Compare 15 and 18 months on a fixed pre-window list. Do not accept pages from the later roster."""
from population import S
from store_coverage import wait_file,read
from base import *
def run():
    earlier=wait_file(R/'january_bridge.json')
    extended=wait_file(R/'prefix_018.json')
    directory=S/read(S/'bridge_directory.json')['directory']
    names=[(directory/n).as_posix() for n in earlier['output_hashes']]
    c=db(threads=1,limit='250MB')
    c.execute(f"""create temp table x as select page_id,rev from read_parquet({names!r})
                 where disposition='no_event_in_15_months'""")
    page=S/'prefix_018.parquet'
    table=dict(c.execute("""select case when f.page_id is null then 'unseen'
            when f.flag<>'candidate' then f.flag
            when x.rev=f.rev then 'candidate_same_revision' else 'candidate_disputed_revision' end as result,
            count(*) from read_parquet(?) f right join x using(page_id) group by 1""",[page.as_posix()]).fetchall())
    c.close()
    assert sum(table.values())==earlier['types']['no_event_in_15_months']
    info=dict(roster=earlier['roster_pin'],prior_start='2023-11',extended_start=extended['start'],
         roster_text=earlier['observed_main_text'],no_event_15=sum(table.values()),outcomes_18=table,
         still_without_18=table['unseen'],admitted=False)
    js(R/'quiet_sensitivity.json',info);print(info)
if __name__=='__main__':run()
