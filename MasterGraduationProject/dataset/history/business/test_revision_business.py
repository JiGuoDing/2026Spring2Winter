"""No fixture is used in a historical result or request."""
import unittest
from datetime import date
from test_rules import HERE,duckdb
from revisions.reference import audit,answers
from revisions.check import job,read,verify,DEST

class RevisionBusiness(unittest.TestCase):
    def test_missing_versions_same_second_and_boundaries(self):
        p=dict(start='2025-01-01',stop='2025-01-04',k=3,min_bytes=10)
        sql={f.stem:f.read_text(encoding='utf8') for f in (HERE/'revisions').glob('*.sql')}
        with duckdb.connect(':memory:',config={'threads':1,'memory_limit':'256MB','max_temp_directory_size':'0B'}) as db:
            db.execute("""create table pairs(page_id bigint,rev bigint,ts timestamp,parent bigint,status varchar,
                 parent_bytes bigint,child_bytes bigint,parent_refs int,child_refs int);
                insert into pairs values
                (1,10,'2024-12-31',9,'paired',1000,5,10,0),
                (1,11,'2025-01-01',10,'paired',5,10,0,1),
                (1,12,'2025-01-01 04:00',11,'paired',10,5,1,0),
                (1,13,'2025-01-02 04:00',12,'paired',5,7,0,0),
                (2,14,'2025-01-02',1,'missing_child',null,null,null,null),
                (2,15,'2025-01-02 12:00',14,'paired',1000,10,null,1),
                (3,16,'2025-01-03 12:00',3,'paired',20,10,1,1),
                (3,17,'2025-01-03 12:00',16,'paired',10,12,1,1),
                (3,18,'2025-01-04',17,'paired',12,1000,1,1);
                create table traffic(page_id bigint,day_utc date,visits bigint);
                insert into traffic values (1,'2025-01-01',0)""")
            data=db.execute('from pairs').fetchall()
            traffic=db.execute('from traffic').fetchall()
            expected=answers(data,traffic,p)
            result=audit(db,sql,p)
            self.assertEqual(result['followup'],[7,2,2])
            self.assertEqual(result['missing_refs'],2)
            self.assertEqual(expected['linked_reversals'],[(1,2,1,1,7)])
            self.assertEqual(expected['longest_revision_gap'],[(1,12,13,86400)])
            self.assertEqual(expected['length_boundary'],[(1,1,1)])
            self.assertEqual(expected['attention_on_change'],[
                (1,11,date(2025,1,1),5,0),(3,16,date(2025,1,3),-10,None)])
            self.assertEqual(expected['byte_turnover'],[(1,3,12,2,10),(3,2,12,-8,4)])
            empty=audit(db,sql,dict(p,start='2025-01-05',stop='2025-01-06'))
            self.assertTrue(all(r['rows']==0 for r in empty['outputs'].values()))

    def test_worker_is_well_formed(self):
        params,source=job()
        self.assertEqual(len(params['queries']),8)
        compile(source,'<worker>','exec')
        verify(read(DEST.stem),params)

if __name__=='__main__':
    unittest.main()
