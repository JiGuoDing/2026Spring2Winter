"""Run python -B -m unittest affinity.test_pages from dataset/history."""
from datetime import date, datetime
import gzip
import json
import unittest

from affinity import pages as p


class DetailQueries(unittest.TestCase):
    def setUp(self):
        self.db = p.duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("""
            CREATE TABLE edits(page_id BIGINT,rev BIGINT,ts TIMESTAMP);
            INSERT INTO edits VALUES (7,1,'2025-01-25 22:00:00'),(7,2,'2025-01-25 23:00:00'),
              (7,3,'2025-01-28 00:00:00'),(2,4,'2025-01-30 10:00:00'),(2,5,'2025-01-31 00:00:00');
            CREATE TABLE cells(page_id BIGINT, day_utc DATE, state VARCHAR);
            INSERT INTO cells VALUES (7,'2025-01-25','other_id'),(7,'2025-01-26','other_title'),
              (7,'2025-01-28','missing_id_only'),(7,'2025-01-29','no_row'),(7,'2025-01-30','no_row');
        """)
        self.bounds = dict(start="2025-01-25",stop="2025-01-31")

    def detail(self,parent,rows):
        tool = p.FOLLOW[parent]
        q = self.db.execute(p.SQL[tool],p.detail_args(parent,self.bounds,rows))
        values = q.fetchall()
        p.base.check_rows(p.SCHEMA[tool],q.description,values)
        return values

    def test_two_full_days_exclude_same_day_and_day_three(self):
        answer = self.detail(p.EDIT,[[7,"2025-01-25",None,None,None]])
        self.assertEqual(answer[0][3:],(2,0,None,"none_in_two_days"))

    def test_censored_and_positive_in_short_window(self):
        cases = [[2,"2025-01-29"],[5,"2025-01-29"],[4,"2025-01-30"]]
        a,b,c = self.detail(p.EDIT,cases)
        self.assertEqual(a[3:],(1,1,datetime(2025,1,30,10),"edited_again"))
        self.assertEqual(b[3:],(1,0,None,"right_censored"))
        self.assertEqual(c[3:],(0,None,None,"right_censored"))

    def test_disjoint_intervals_for_same_page(self):
        rows = self.detail(p.GAP,[[7,"2025-01-28",3],[7,"2025-01-25",2]])
        self.assertEqual(rows[0],(1,7,date(2025,1,28),date(2025,1,30),0,0,1,2,1,1))
        self.assertEqual(rows[1][4:],(1,1,0,0,1,2))

    def test_empty_results_and_window_end(self):
        for parent in p.FOLLOW:
            self.assertIsNone(p.detail_args(parent,self.bounds,[]))
        lo,hi = date(2025,1,25),date(2025,1,31)
        self.assertEqual(list(p._gaps(lambda d:d.day in (25,27,28,30),lo,hi,2)),[("2025-01-27",2)])


class ReleaseTests(unittest.TestCase):
    def test_policy_time_and_scope(self):
        source = p.Inputs()
        db = p.Backend(source,"villages")
        self.addCleanup(db.close)
        at = "2025-02-01T12:00:00Z"
        args = dict(width_days=3)
        with self.assertRaises(PermissionError):
            db.execute(p.EDIT,args,at,"gamma")
        with self.assertRaises(ValueError):
            db.execute(p.EDIT,dict(args,stop="2025-02-02"),at,"alpha")
        with self.assertRaises(ValueError):
            db.execute(p.EDIT,args,at,"alpha",signed_step=dict(scope="wrong"))
        result = db.execute(p.GAP,dict(args,k=10,min_days=2),at,"beta")
        self.assertEqual(result["bounds"]["stop"],"2025-01-31")
        for first,second in zip(result["rows"],result["values"],strict=True):
            self.assertEqual(sum(second[4:8]),first[2])

    @unittest.skipUnless((p.OUT/"manifest.json").exists(),"Run the complete v5 contract validation first")
    def test_all_independent_inputs(self):
        for name,entry in json.loads((p.OUT/"manifest.json").read_bytes()).items():
            self.assertEqual(entry,dict(bytes=(p.OUT/name).stat().st_size,sha256=p.base._sha(p.OUT/name)))
        with gzip.open(p.OUT/"checks.jsonl.gz") as stream:
            checks = [json.loads(line) for line in stream]
        self.assertEqual(p.Counter(c["parent"] for c in checks),{p.EDIT:303,p.GAP:158})
        self.assertEqual(len({r["id"] for r in checks}),461)
        self.assertEqual(len({r["scope"] for r in checks}),10)
        self.assertTrue(all(r["sql_calls"]==1+bool(r["detail_rows"]) for r in checks))


if __name__ == "__main__":
    unittest.main()
