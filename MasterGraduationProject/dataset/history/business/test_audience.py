"""Synthetic fixtures stay in DuckDB memory. They are never workload or sampling inputs."""
import unittest,random
from datetime import date,timedelta
from test_rules import HERE,duckdb
from audience.reference import audience_answers,build_stages,execute_query,staged_sql
from audience.execute import query_opening

folder=HERE/'audience'
queries={f.stem:f.read_text(encoding='utf8') for f in sorted(folder.glob('*.sql'))}
params=dict(start='2025-01-01',split='2025-01-03',stop='2025-01-05',k=3,min_members=2)

class Audience(unittest.TestCase):
    def test_standalone_query_boundaries(self):
        p=dict(start='2025-01-25',split='2025-01-28',stop='2025-01-31',k=1,min_members=2)
        for change in [dict(split='2025-01-29'),dict(stop='2025-02-01',start='2025-01-24'),
                       dict(start='2025-01-27',stop='2025-01-29'),dict(k=0),dict(k=True)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                query_opening(None,'leader_sensitivity',dict(p,**change))
        with self.assertRaises(ValueError):
            query_opening(None,'../growth_top',p)
        with duckdb.connect(':memory:',config={'threads':1}) as db:
            db.execute("""create table traffic as select 1 as page_id,d::date as day_utc,1 as visits
                from generate_series(date '2025-01-25',date '2025-01-30',interval '1 day') as t(d)""")
            self.assertEqual(query_opening(db,'leader_sensitivity',p),
                             [(date(2025,1,d),1,1) for d in (28,29,30)])

    def check_paths(self,series,p=params):
        db=duckdb.connect(':memory:',config={'threads':1})
        self.addCleanup(db.close)
        db.execute("""create table pages(page_id int,title varchar);
            insert into pages values (1,'A'),(2,'B'),(3,'C'),(4,'D'),(5,'E');
            create table sources(page_id int,parsed varchar);
            insert into sources values (1,'ok'),(2,'ok'),(3,'ok'),(5,'ok');
            create table tokens(page_id int,kind varchar,target varchar);
            insert into tokens values (1,'category','X'),(1,'category','X'),(2,'category','X'),
                (3,'category','X'),(1,'category','Y'),(2,'category','Y'),
                (1,'link','A'),(2,'link','A'),(2,'link','A'),(3,'link','A'),(3,'link','B');
            create table edits(page_id int,ts timestamp);
            insert into edits values (1,'2025-01-02'),(1,'2025-01-03 23:59:59'),
                (1,'2025-01-04'),(2,'2025-01-05'),(4,'2025-01-04');
            create table traffic(page_id int,day_utc date,visits bigint);
            insert into traffic values (1,'2024-12-31',9999),(2,'2025-01-05',9999)""")
        records=[(i,date(2025,1,1)+timedelta(days=j),v) for i,x in enumerate(series,1)
                 for j,v in enumerate(x) if v is not None]
        if records:
            db.executemany('insert into traffic values (?,?,?)',records)
        data={t:db.execute('from '+t).fetchall() for t in ['pages','sources','tokens','traffic','edits']}
        expected=audience_answers(data,p)
        self.assertEqual(set(queries),set(expected))
        build_stages(db,p)
        for key,sql in queries.items():
            with self.subTest(name=key):
                self.assertEqual(execute_query(db,sql,p),expected[key])
                self.assertEqual(execute_query(db,staged_sql(key,sql),p),expected[key])
        return expected

    def test_ties_missing_totals_and_multimembership(self):
        rows=self.check_paths([[0,0,4,4],[4,5,2,3],[1,2,None,10000],[1,2,5,6],[2,2,1,2]])
        self.assertEqual(rows['half_reach'],[('prior',16,1),('recent',27,2)])
        self.assertEqual(rows['leader_peers'],[(1,8,2,1,0),(4,8,None,None,None),(5,-1,0,0,0)])
        self.assertEqual(rows['leader_sources'],[(1,8,2,1,5),(4,8,0,0,None),(5,-1,0,0,None)])
        self.assertEqual(rows['fragile_categories'],[('X',2,4,1,-4),('Y',2,4,1,-4)])
        self.assertEqual(rows['leader_edit_lag'],[(1,8,date(2025,1,3),0),
                                                 (4,8,date(2025,1,4),0),(5,-1,date(2025,1,4),None)])
        self.assertEqual(rows['leader_impact'][0],(1,8,date(2025,1,3),4,4))
        self.assertEqual(rows['share_gains'][0],(1,8,128,432))

    def test_sparse_and_zero(self):
        rows=self.check_paths([[0,0,0,0],[0,0,0,0],[0,None,1,2]])
        self.assertEqual(rows['half_reach'],[('prior',0,None),('recent',0,None)])
        self.assertEqual(rows['share_gains'],[])
        self.assertEqual(rows['leader_sources'],[(1,0,2,1,0),(2,0,1,0,None)])
        self.assertEqual(rows['leader_edit_lag'][1][-1],None)
        self.assertTrue(all(not value for value in self.check_paths([]).values()))

    def test_omit_pair_keeps_original_denominator(self):
        rows=self.check_paths([[0,0,100,0],[0,0,5,5],[0,None,0,9999]],dict(params,k=1))
        self.assertEqual(rows['leader_sensitivity'],[(date(2025,1,3),1,0),(date(2025,1,4),1,1)])

    def test_incomplete_days_and_ranking(self):
        rng=random.Random(27)
        for k in [1,2,3,5]:
            self.check_paths([[rng.choice([None,0,1,2,3,10,10**10]) for _ in range(4)]
                               for _ in range(5)],dict(params,k=k))

if __name__=='__main__':
    unittest.main()
