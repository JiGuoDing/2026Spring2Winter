"""From dataset/history run python -B -m unittest continuity.test_pages."""
from datetime import date, datetime
import gzip
import json
import unittest

from continuity import pages as p


class DailyTools(unittest.TestCase):
    def setUp(self):
        db = p.duckdb.connect(":memory:",config={"threads":1,"memory_limit":"48MB","max_temp_directory_size":"0B"})
        self.addCleanup(db.close)
        db.execute("""
          CREATE TABLE traffic(page_id BIGINT,day_utc DATE,visits BIGINT);
          INSERT INTO traffic VALUES (4,'2025-01-25',0),(4,'2025-01-26',12),(4,'2025-01-28',12),
            (4,'2025-01-29',1),(7,'2025-01-24',9),(7,'2025-01-25',3),(7,'2025-01-26',1);
          CREATE TABLE edits(page_id BIGINT,rev BIGINT,ts TIMESTAMP);
          INSERT INTO edits VALUES (4,9,'2025-01-26 03:00:00'),(4,10,'2025-01-26 04:00:00'),
            (4,11,'2025-01-29 05:00:00'),(4,12,'2025-01-31 00:00:00');
        """)
        self.db = db
        self.bounds = dict(start="2025-01-25",stop="2025-01-31")

    def detail(self,parent,rows):
        tool = p.FOLLOW[parent]
        q = self.db.execute(p.SQL[tool],p.detail_args(parent,self.bounds,rows))
        out = q.fetchall()
        p.check_rows(p.SCHEMA[tool],q.description,out)
        return out

    def test_signed_change_missing_and_multiple_intervals_for_one_page(self):
        result = self.detail("rolling/edit_clusters",[
            [4,"2025-01-26 23:55:00","2025-01-27 00:20:00",3],
            [4,"2025-01-28 00:00:00","2025-01-28 00:50:00",2],
            [7,"2025-01-25 02:00:00","2025-01-25 02:04:00",2]])
        self.assertEqual(result[0][4:],(date(2025,1,25),"observed",0,date(2025,1,28),"observed",12,12))
        self.assertEqual(result[1][5:7],("unobserved",None))
        self.assertEqual(result[2][5:7],("outside",None))
        self.assertIsNone(result[1][-1])
        self.assertIsNone(result[2][-1])

    def test_peak_tie_and_no_edits(self):
        result = self.detail("repeat_leaders",[[7,2,1],[4,2,2]])
        self.assertEqual(result,[(1,7,2,date(2025,1,25),3,0,0),(2,4,4,date(2025,1,26),12,2,3)])

    def test_gap_threshold_and_window_edge(self):
        times = [datetime(2025,1,25,0),datetime(2025,1,25,1),datetime(2025,1,25,2,0,1),
                 datetime(2025,1,25,3),datetime(2025,1,26,0)]
        self.assertEqual(list(p._runs(times,date(2025,1,25),date(2025,1,26))),
                         [(times[0],times[1],2),(times[2],times[3],2)])

    def test_empty_parent_skips_both_tools(self):
        for parent in p.FOLLOW:
            self.assertIsNone(p.detail_args(parent,self.bounds,[]))


class RealInputs(unittest.TestCase):
    def test_denial_before_sql_and_signed_step_validation(self):
        inputs = p.Inputs()
        backend = p.Backend(inputs,"villages")
        self.addCleanup(backend.close)
        args = dict(k=10,width_days=3,min_days=2)
        at = "2025-02-12T00:05:00Z"
        with self.assertRaises(PermissionError):
            backend.execute("repeat_leaders",args,at,"gamma")
        answer = backend.execute("repeat_leaders",args,at,"alpha")
        self.assertEqual(answer["bounds"]["stop"],"2025-02-11")
        self.assertEqual(len(answer["rows"]),len(answer["values"]))
        self.assertRaises(ValueError,backend.execute,"repeat_leaders",args,at,"alpha",dict(tool="changed"))

    @unittest.skipUnless((p.OUT/"manifest.json").exists(),"Run the signed v5 validation first")
    def test_audit_coverage(self):
        for name,entry in json.loads((p.OUT/"manifest.json").read_bytes()).items():
            self.assertEqual(entry,dict(bytes=(p.OUT/name).stat().st_size,sha256=p._sha(p.OUT/name)))
        with gzip.open(p.OUT/"checks.jsonl.gz") as f:
            checks = [json.loads(line) for line in f]
        self.assertEqual(len(set(r["id"] for r in checks)),500)
        self.assertEqual(len(set(r["scope"] for r in checks)),10)
        self.assertTrue(all(r["sql_calls"]==1+bool(r["detail_rows"]) for r in checks))
        self.assertEqual([r["v5_row"] for r in checks],sorted(r["v5_row"] for r in checks))


if __name__ == "__main__":
    unittest.main()
