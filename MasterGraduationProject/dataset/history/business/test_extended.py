"""In-memory boundary tests. Fixture rows are isolated from historical data."""
from test_rules import HERE,duckdb
import re,unittest
from extended.reference import reduce_facts

class ExtendedTests(unittest.TestCase):
    def test_aggregations(self):
        c=duckdb.connect(':memory:')
        self.addCleanup(c.close)
        c.execute("""
          create table pages(page_id int, title varchar, rev int, nbytes int);
          insert into pages values (1,'A',11,2000),(2,'B',22,3000),(3,'C',33,6000);
          create table sources(page_id int,rev int,stamp timestamp,digest varchar,ref_count int,parsed varchar);
          insert into sources values(1,11,null,null,0,'ok'),(2,22,null,null,2,'ok');
          create table tokens(page_id int,rev int,kind varchar,target varchar,lo int,hi int);
          insert into tokens values(1,11,'category','X',1,10),(1,11,'category','X',11,20),
            (1,11,'category','Y',21,30),(2,22,'category','X',0,10),(2,22,'category','Y',11,20),
            (2,22,'category','Z',21,30),(1,11,'link','Ab',40,46),(1,11,'link','Ab',47,53);
          create table edit_size(page_id int,rev int,ts timestamp,parent int,nbytes int);
          insert into edit_size values(2,20,'2025-01-26',19,2600),(2,21,'2025-01-27',20,3000),
            (2,22,'2025-01-28',21,2800),(3,33,'2025-01-30',22,6000),(1,11,'2025-01-31',0,2000);
          create view edits as select page_id,rev,ts,parent from edit_size;
          create table cells as select p.page_id,d::date day_utc,
            case when p.page_id=1 then if(d::date<'2025-01-29',0,10)
                 when p.page_id=2 then 1 when d::date='2025-01-29' then 999 end as exact_visits,
            null::int as unnumbered, null::int as other_id,null::int as alias_visits,false as unstable,
            case when exact_visits is null then 'no_row' when exact_visits=0 then 'direct_zero' else 'direct_positive' end as state
            from pages p cross join generate_series(date '2025-01-27',date '2025-01-30',interval 1 day) dd(d);
          create view traffic as select page_id,day_utc,null::timestamp ready,exact_visits visits from cells where exact_visits is not null;
        """)
        facts={k:c.execute('from '+k).fetchall() for k in ('pages','sources','edit_size','tokens','cells')}
        p=dict(start='2025-01-27',stop='2025-01-31',split='2025-01-29',k=2,min_days=2,min_members=2,min_bytes=4096,prefix='A')
        expected=reduce_facts(facts,p)
        queries={f.stem:f.read_text(encoding='utf8') for f in (HERE/'extended').glob('*.sql')}
        self.assertEqual(set(queries),set(expected))
        for name,q in queries.items():
            got=c.execute(q,{s:p[s] for s in re.findall(r'\$([a-z_]+)',q)}).fetchall()
            self.assertEqual(expected[name],got,name)
        self.assertEqual(expected['leader_edits'],[(1,20,0,0),(2,0,2,0)])
        self.assertEqual(expected['unmatched_runs'],[(3,'2025-01-27',2)])
        self.assertEqual(expected['category_overlap'],[('X','Y',2)])
        self.assertEqual(expected['byte_changes'],[(2,1,1,0,-200),(3,0,1,None,None)])
        self.assertEqual(expected['peak_day'][0],(1,'2025-01-29',10,4))
        self.assertEqual(expected['link_prefix'],[(2,1,1,1)])
        c.execute("""create table pairs(page_id int,ts timestamp,parent_bytes int,child_bytes int,parent_refs int,child_refs int);
          insert into pairs values (1,'2025-01-27',20,30,2,3),(1,'2025-01-29',30,29,3,1),
            (1,'2025-01-30',29,29,1,1),(2,'2025-01-29',null,null,null,null),(1,'2025-01-31',29,100,1,999)""")
        checks={'revision_changes':[(1,3,3,0,10,9),(2,1,0,1,None,None)],
                'citation_changes':[(1,3,3,1,1,1,0,-1),(2,1,0,0,0,0,1,None)]}
        for key,desired in checks.items():
            sql=(HERE/'versions'/(key+'.sql')).read_text(encoding='utf8')
            self.assertEqual(desired,c.execute(sql,dict(start=p['start'],stop=p['stop'])).fetchall())
if __name__=='__main__':unittest.main()
