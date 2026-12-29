"""Run python -B -m unittest relations.test_pages from dataset/history."""
from datetime import datetime
import gzip
import json
import unittest

from relations import pages as p


class FollowUps(unittest.TestCase):
    def setUp(self):
        self.db = p.duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.bounds = dict(start="2025-01-25",stop="2025-01-31")
        self.db.execute("""
            CREATE TABLE edits(page_id BIGINT,ts TIMESTAMP);
            INSERT INTO edits VALUES (4,'2025-01-25 12:00:00'),(4,'2025-01-25 13:00:00'),
                (4,'2025-01-30'),(4,'2025-01-31'),(9,'2025-01-26'),(2,'2025-01-24');
            CREATE TABLE pairs(page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT,
                               parent_refs INTEGER,child_refs INTEGER);
            INSERT INTO pairs VALUES (7,11,'2025-01-25',10,2,0),(7,12,'2025-01-26',11,0,2),
                (7,13,'2025-01-26 00:01',12,2,3),(1,8,'2025-01-27',7,0,2),
                (1,9,'2025-01-28',8,NULL,NULL),(1,10,'2025-01-30',9,3,3),
                (3,2,'2025-01-30',1,0,3),(3,3,'2025-01-31',2,3,0),
                (4,2,'2025-01-29',1,0,3),(4,4,'2025-01-30',3,3,2);
        """)

    def follow(self,parent,rows):
        child = p.FOLLOW[parent]
        q = self.db.execute(p.SQL[child],p.detail_args(parent,self.bounds,rows))
        values = q.fetchall()
        p.base.check_rows(p.SCHEMA[child],q.description,values)
        return values

    def test_distinct_days_and_all_peak(self):
        a,b,c = self.follow(p.PEAK,[[4,2,1],[9,6,1],[2,1,0]])
        self.assertEqual(a,(1,4,2,1,4,1,2,8))
        self.assertEqual(b,(2,9,6,1,0,0,None,None))
        self.assertEqual(c,(3,2,1,0,5,0,0,5))

    def test_nonpeak_evidence_cannot_be_inferred_from_parent(self):
        keys = [[4,2,1]]
        original = self.follow(p.PEAK,keys)
        self.db.execute("INSERT INTO edits VALUES (4,'2025-01-28'),(4,'2025-01-29')")
        changed = self.follow(p.PEAK,keys)
        self.assertEqual(original[0][:5],changed[0][:5])
        self.assertEqual(changed[0][5:],(3,-2,8))

    def test_both_directions_in_chronological_order(self):
        a,b = self.follow(p.CITATION,[[7,"2025-01-26T00:00:00Z","2025-01-25T00:00:00Z",0]])
        self.assertEqual(a,(1,7,datetime(2025,1,25),"lost",11,datetime(2025,1,26),12,2,"reversed"))
        self.assertEqual(b,(2,7,datetime(2025,1,26),"gained",12,datetime(2025,1,26,0,1),13,3,"retained"))

    def test_censored_unverified_and_broken_chain(self):
        a,b,c = self.follow(p.CITATION,[[1,"2025-01-27T00:00:00Z",None,1],[2,None,None,0],
                                        [3,"2025-01-30T00:00:00Z",None,0],[4,"2025-01-29T00:00:00Z",None,0]])
        self.assertEqual(a[6:],(9,None,"unverified"))
        self.assertEqual(b[5:],(None,None,None,"no_later_revision"))
        self.assertEqual(c[6:],(4,None,"unlinked"))

    def test_empty_selection(self):
        for parent in p.FOLLOW:
            self.assertIsNone(p.detail_args(parent,self.bounds,[]))
        self.assertIsNone(p.detail_args(p.CITATION,self.bounds,[[1,None,None,3]]))


class SignedSource(unittest.TestCase):
    def test_only_permitted_parameters_and_tenant(self):
        source = p.Inputs()
        db = p.Backend(source,"villages")
        self.addCleanup(db.close)
        at = "2025-02-01T12:00:00Z"
        args = dict(width_days=3)
        for parent in p.FOLLOW:
            with self.assertRaises(PermissionError):
                db.execute(parent,args,at,"gamma")
            for invalid in (dict(args,stop="2025-02-01"),dict(width_days=3.0),dict(args,page_ids=[1])):
                with self.assertRaises(ValueError):
                    db.execute(parent,invalid,at,"alpha")
            with self.assertRaises(ValueError):
                db.execute(parent,args,at,"alpha",signed_step={"scope":"wrong"})
            verified = db.execute(parent,args,at,"alpha")
            self.assertEqual(verified["bounds"],dict(start="2025-01-25",stop="2025-01-31"))
            question = p.text(parent,"villages",verified["bounds"])
            self.assertEqual(set(question),{"zh","en"})
            self.assertTrue(all("2025-01-30" in q for q in question.values()))
        with self.assertRaises(ValueError):
            p.text(p.CITATION,"cohort",verified["bounds"])

    @unittest.skipUnless((p.OUT/"manifest.json").exists(),"First run python -B -m relations.pages")
    def test_all_independent_v5_inputs(self):
        for name,entry in json.loads((p.OUT/"manifest.json").read_bytes()).items():
            self.assertEqual(entry,dict(bytes=(p.OUT/name).stat().st_size,sha256=p.base._sha(p.OUT/name)))
        with gzip.open(p.OUT/"checks.jsonl.gz") as stream:
            checks = [json.loads(line) for line in stream]
        self.assertEqual(len({c["id"] for c in checks}),609)
        self.assertEqual([c["v5_row"] for c in checks],sorted({c["v5_row"] for c in checks}))
        self.assertEqual(p.Counter(c["parent"] for c in checks),{p.PEAK:289,p.CITATION:320})
        self.assertEqual(p.Counter(c["status"] for c in checks),
                         {"verified":388,"empty_parent_skipped":5,"no_selected_keys":216})
        self.assertTrue(all(c["sql_calls"]==1+bool(c["detail_rows"]) for c in checks))
        self.assertTrue(all(c["detail_rows"]==c["parent_rows"] for c in checks if c["parent"]==p.PEAK))
        self.assertTrue(all(0<c["parent_rows"] and c["parent"]==p.CITATION
                            for c in checks if c["status"]=="no_selected_keys"))


if __name__ == "__main__":
    unittest.main()
