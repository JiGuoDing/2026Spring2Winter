"""Run from dataset/history with python -B -m unittest longscan.test_trend."""
from fractions import Fraction
import gzip
import json
import re
from statistics import median
import unittest

from longscan import trend as t


AT = "2025-02-01T00:00:00Z"
K = dict(k=20)


class Contracts(unittest.TestCase):
    def test_policy_and_clock(self):
        for tool in t.TOOLS:
            for invalid in (dict(k=9),dict(k=10.0),dict(k=True),dict(k=10,page_ids=[7]),dict(k=20,stop=AT)):
                with self.assertRaises(ValueError):
                    t.bindings(tool,invalid,AT,"alpha")
            with self.assertRaises(ValueError):
                t.bindings(tool,K,AT,"alpha","all")
            with self.assertRaises(ValueError):
                t.bindings(tool,K,"2025-03-01T00:00:00Z","alpha")
            with self.assertRaises(PermissionError):
                t.text(tool,K,AT,"gamma")
            origin = t.bindings(tool,dict(k=10),"2025-02-01T12:30:00+08:00","beta")
            self.assertEqual(origin["clock"],t.START)
            self.assertEqual(origin["start"],t.base.FIRST_DAY)
            self.assertEqual((origin["stop"]-origin["start"]).days,14)
            for question in t.text(tool,K,AT,"alpha").values():
                self.assertIn("2025-01-17",question)
                self.assertIn("2025-01-30",question)
                self.assertNotIn("page_ids",question)

    def test_all_91_distinct_slopes_and_exact_median(self):
        terms = re.findall(r"\(d(\d+)-d(\d+)\)\*(\d+)",t.SQL[t.RANK])
        self.assertEqual(sorted(tuple(map(int,r)) for r in terms),
                         [(j,i,360360//(j-i)) for j in range(1,14) for i in range(j)])
        for seq in ([5]*14,list(range(14)),list(reversed(range(14))),
                    [33,62,79,88,12,21,40,38,6,1,28,90,45,99]):
            exact = median(Fraction(seq[j]-seq[i],j-i) for j in range(1,14) for i in range(j))
            self.assertEqual(Fraction(t.rank(seq),t.SCALE),exact)


class TinyDatabase(unittest.TestCase):
    def setUp(self):
        self.db = t.duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                      "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("""
            CREATE TABLE traffic(page_id BIGINT,day_utc DATE,ready TIMESTAMP,visits BIGINT);
            CREATE TABLE edits(page_id BIGINT,rev BIGINT,ts TIMESTAMP);
            INSERT INTO traffic
            SELECT p, DATE '2025-01-17'+i::INT,
                   TIMESTAMP '2025-01-19'+i*INTERVAL '1 day'
                     + IF(p=6 AND i=13, INTERVAL '1 second', INTERVAL '0 second'),
                   CASE WHEN p=3 THEN 150-i WHEN p=4 THEN 250 WHEN p=7 THEN 20+2*i+IF(i IN (2,6),100,0)
                        ELSE 20+p*0+2*i END
            FROM range(1,8) a(p),range(14) b(i) WHERE p<>5 OR i<>10;
            INSERT INTO edits VALUES (1,10,'2025-01-16'),(1,11,'2025-01-17'),
                (7,20,'2025-01-18'),(7,21,'2025-01-19'),(7,22,'2025-01-19 02:00'),(7,23,'2025-02-01');
        """)
        self.args = t.bindings(t.REVIEW,K,AT,"alpha")

    def run_sql(self,tool,args):
        q = self.db.execute(t.SQL[tool],args)
        rows = q.fetchall()
        t.base.check_rows(t.SCHEMA[tool],q.description,rows)
        return rows

    def test_ties_nonpositive_missing_and_delayed(self):
        rows = self.run_sql(t.RANK,self.args)
        self.assertEqual(rows,[(p,2*t.SCALE,t.SCALE) for p in (1,2,7)])
        a,b,c = self.run_sql(t.REVIEW,t.detail_args(self.args,rows))
        self.assertEqual(a,(1,1,t.base.FIRST_DAY,20,40*t.SCALE,0,2*t.SCALE,1,None))
        self.assertEqual(b[-2:],(0,None))
        self.assertEqual(c,(3,7,t.base.FIRST_DAY+2*t.DAY,124,40*t.SCALE,200*t.SCALE,2*t.SCALE,2,1))

    def test_empty_and_slope_consumed(self):
        self.assertIsNone(t.detail_args(self.args,[]))
        original = self.run_sql(t.REVIEW,t.detail_args(self.args,[(2,2*t.SCALE,t.SCALE)]))
        slower = self.run_sql(t.REVIEW,t.detail_args(self.args,[(2,t.SCALE,t.SCALE)]))
        self.assertEqual(original[0][2],t.base.FIRST_DAY)
        self.assertEqual(slower[0][2],t.base.FIRST_DAY+13*t.DAY)
        self.assertEqual(slower[0][4:6],(53*t.SCALE,13*t.SCALE))


@unittest.skipUnless((t.OUT/"manifest.json").is_file(),"First run python -B -m longscan.trend")
class CompleteRun(unittest.TestCase):
    def test_inputs_and_outputs(self):
        manifest = json.loads((t.OUT/"manifest.json").read_bytes())
        for key,root in (("inputs",t.HISTORY),("files",t.OUT)):
            for name,digest in manifest[key].items():
                self.assertEqual(t.base._sha(root/name),digest)
        report = json.loads((t.OUT/"report.json").read_bytes())
        self.assertEqual(report["totals"],dict(pages=162596,traffic=4493352,revisions=96839))
        self.assertEqual(report["sql_calls"],56)
        self.assertEqual(report["first_rows"],report["second_rows"])
        with gzip.open(t.OUT/"daily.jsonl.gz") as stream:
            results = [json.loads(line) for line in stream]
        self.assertEqual([r["at"] for r in results],[t._wire(t.START+i*t.DAY) for i in range(28)])
        for row in results:
            self.assertEqual(row["counts"]["pair_slopes"],row["counts"]["complete_pages"]*91)
            self.assertEqual([r[0] for r in row["first"]],row["bindings"]["page_ids"])
            self.assertEqual([r[1] for r in row["first"]],row["bindings"]["slope_nums"])
            self.assertEqual(row["parent_sha256"],t._digest(row["first"]))
            self.assertEqual([r[1] for r in row["second"]],row["bindings"]["page_ids"])
            self.assertEqual(len(row["first"]),20)
            self.assertGreater(min(row["first_ns"],row["second_ns"]),0)
            self.assertTrue(row["verified"])
            for tool in t.TOOLS:
                self.assertEqual(row["text"][tool],t.text(tool,K,row["at"],row["tenant"]))
                self.assertEqual(set(row["text"][tool]),{"zh","en"})


if __name__=="__main__":
    unittest.main()
