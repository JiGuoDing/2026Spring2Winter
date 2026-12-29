"""Unit tests only. No requests or rows from these cases enter the historical database."""
import sys, unittest, re
from pathlib import Path
from datetime import date, datetime
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
sys.path.append(str(HERE.parents[2]/'design/research/public_data_audit_20261224/.deps'))
import duckdb
from lexical import scan
from reference import independent

class BusinessTests(unittest.TestCase):
    def test_positions(self):
        s='中<!-- <ref/> -->[[Category:T|X]]<pre>[[B]]</pre>[[A#B|Z]]<ref name="a>b"/>'
        self.assertEqual([(k,t,s[i:j]) for k,t,i,j in scan(s)],[
            ('ref','','<ref name="a>b"/>'),('category','T','[[Category:T|X]]'),('link','A','[[A#B|Z]]')])
        self.assertIsNone(scan('<nowiki>[[A]]'))
        self.assertEqual(scan('[[:Category:T]]<nowiki/>[[File:A]]'),[])
    def test_boundaries(self):
        db=duckdb.connect(':memory:')
        self.addCleanup(db.close)
        db.execute("""
        create table pages(page_id int,title varchar,rev int,nbytes int);
        insert into pages values (1,'Ab',11,5000),(2,'Ac',22,8000),(3,'D',33,6000),(4,'E',44,3000);
        create table sources(page_id int,rev int,stamp timestamp,digest varchar,ref_count int,parsed varchar);
        insert into sources values(2,22,null,null,1,'ok'),(3,33,null,null,0,'ok'),(4,44,null,null,0,'ok');
        create table tokens(page_id int,rev int,kind varchar,target varchar,lo int,hi int);
        insert into tokens values(2,22,'link','B',1,6),(2,22,'link','B',8,13),(3,33,'link','B',2,7),
         (2,22,'category','C',15,30),(3,33,'category','C',15,30),(3,33,'category','C',31,46);
        create table traffic(page_id int,day_utc date,ready timestamp,visits int);
        insert into traffic values (1,'2025-01-29',null,0),(2,'2025-01-29',null,1),(3,'2025-01-29',null,2),
         (1,'2025-01-30',null,9),(2,'2025-01-30',null,10),(3,'2025-01-30',null,6),(4,'2025-01-30',null,500);
        create table edits(page_id int,rev int,ts timestamp,parent int);
        insert into edits values(1,5,'2025-01-29',0),(1,6,'2025-01-30',5),(1,7,'2025-01-30 23:59:59',6),
        (3,33,'2025-01-30',32),(2,22,'2025-01-31',0),(4,44,'2025-01-28 23:59:59',0)
        """)
        params=dict(start='2025-01-29',split='2025-01-30',stop='2025-01-31',min_days=2,
                    min_members=2,min_bytes=4000,k=2,threshold=5,prefix='A',min_edits=1)
        inputs={t:db.execute('from '+t).fetchall() for t in ('pages','sources','edits','traffic','tokens')}
        answer=independent(inputs,params)
        sqls={f.stem:f.read_text(encoding='utf8') for f in HERE.glob('*.sql')}
        self.assertEqual(set(sqls),set(answer))
        for name,query in sqls.items():
            binding={key:params[key] for key in re.findall(r'\$([a-z_]+)',query)}
            self.assertEqual(answer[name],db.execute(query,binding).fetchall(),name)
        self.assertEqual(answer['prefix_roots'],[(1,5,'2025-01-29T00:00:00')])
        self.assertEqual(answer['edit_days'],[('2025-01-29',1,1),('2025-01-30',2,3)])
        self.assertEqual(answer['shared_links'],[('C','B',2)])
        self.assertEqual(answer['repeat_edits'],[(1,2,3)])
        self.assertEqual(answer['long_uncited'],[(3,33,6000)])
        self.assertEqual(answer['growth_top'],[(1,0,9,9),(2,1,10,9)])
        self.assertEqual(answer['rank_then_check'],[(1,9,2,None,'unknown'),(2,9,0,1,'below')])
        self.assertEqual(answer['check_then_rank'],[(3,4,1)])
if __name__=='__main__':unittest.main()
