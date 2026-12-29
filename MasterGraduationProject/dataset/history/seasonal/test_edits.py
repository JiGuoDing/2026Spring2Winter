"""Run python -B -m unittest seasonal.test_edits from dataset/history."""
from datetime import date,datetime
import json
import unittest
from unittest.mock import patch

from expanded.wiki import duckdb
from seasonal import edits as e,edit_worker as w


AT = "2025-02-01T00:00:00Z"


class Parameters(unittest.TestCase):
    def test_clocks_and_bilingual_scope(self):
        for m in (3,6):
            params = dict(months=m)
            for day in range(1,29):
                at = f"2025-02-{day:02}T23:59:59Z"
                for tool in e.TOOLS:
                    args = e.bindings(tool,params,at,"beta")
                    self.assertEqual(args["stop"],"2025-02-01")
                    self.assertEqual(args["start"],"2024-11-01" if m==3 else "2024-08-01")
                    questions = e.text(tool,params,at,"alpha")
                    self.assertEqual(set(questions),{"zh","en"})
                    self.assertTrue(all(args["start"] in s and "2025-01-31" in s for s in questions.values()))
        self.assertEqual(e.bindings(e.RANK,dict(months=6),"2025-03-01T01:00:00+08:00","alpha")["stop"],
                         "2025-02-01")

    @patch.object(e,"_run",side_effect=AssertionError("Remote access before validation"))
    def test_policy_and_untrusted_inputs(self,run):
        for tool in e.TOOLS:
            for invalid in (dict(months=4),dict(months=True),dict(months=3.0),dict(months=6,ids=[1]),{}):
                with self.assertRaises(ValueError):
                    e.execute(tool,invalid,AT,"alpha")
            with self.assertRaises(PermissionError):
                e.execute(tool,dict(months=6),AT,"gamma")
            with self.assertRaises(ValueError):
                e.execute(tool,dict(months=6),AT,"alpha","all")
            with self.assertRaises(ValueError):
                e.execute(tool,dict(months=6),"2025-02-01T01:00:00+08:00","alpha")
        run.assert_not_called()


class LocalBoundaryCases(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.params = dict(start=date(2024,11,1),stop=w.END,asof=datetime(2025,2,1))
        self.db.execute("""CREATE TABLE events(page_id BIGINT,rev BIGINT,parent BIGINT,
            ts TIMESTAMP,content_hash VARCHAR,ns INTEGER,entity VARCHAR)""")

    def test_days_distinct_all_months_and_tie_order(self):
        raw = []
        for p in (9,4,2,7):
            for d in ("2024-11-01","2024-12-03","2025-01-31","2025-02-01"):
                if p==2 and d.startswith("2024-12"):
                    continue
                raw.append((p,len(raw)+1,d))
        raw.append((7,100,"2024-12-03"))
        self.db.executemany("INSERT INTO events VALUES (?,?,0,?,NULL,0,'revision')",raw)
        self.db.execute("""INSERT INTO events VALUES (2,101,0,'2024-12-04',NULL,1,'revision'),
            (2,102,0,'2024-12-06',NULL,0,'page'),(2,-1,0,'2024-12-08',NULL,0,'revision')""")
        q = w.measure(self.db,e.SQL[e.RANK],self.params)
        self.assertEqual(q["rows"],[(7,w.SCALE//31,w.SCALE,3,4),(4,w.SCALE//31,w.SCALE,3,3),
                                    (9,w.SCALE//31,w.SCALE,3,3)])
        selected = sorted((p,datetime.fromisoformat(t)) for p,_,t in raw if t<"2025-02-01")
        expected,counts = w.rank_reference(selected,self.params["start"],w.END)
        self.assertEqual(q["rows"],expected)
        self.assertEqual(counts["eligible_ids"],3)

    def test_parent_link_not_adjacent_rows(self):
        a,b = "a"*31,"b"*31
        raw = [(7,11,0,"2024-11-01",a),(7,12,11,"2024-11-02",b),
               (7,13,100,"2024-11-02",a),(7,14,12,"2024-11-02",a),
               (7,15,14,"2025-01-30",None),(7,16,15,"2025-01-31",a),
               (7,17,12,"2024-11-01",a),(3,100,11,"2024-11-02",b)]
        self.db.executemany("INSERT INTO events VALUES (?,?,?,?,?,0,'revision')",
                            raw+[(7,20,12,"2025-02-01",a)])
        ids = [7,3]
        rows = w.measure(self.db,e.SQL[e.REVIEW],dict(self.params,ids=ids))["rows"]
        self.assertEqual(rows[0],(1,7,7,4,2,1,1,datetime(2024,11,2)))
        self.assertEqual(rows[1],(2,3,1,1,0,0,0,None))
        self.assertEqual(rows,w.restore_reference(
            [(p,r,datetime.fromisoformat(t),parent,digest) for p,r,parent,t,digest in raw],ids))

    def test_empty_parent(self):
        q = w.measure(self.db,e.SQL[e.RANK],self.params)
        self.assertEqual(q["rows"],[])
        bounds = e.bindings(e.REVIEW,dict(months=3),AT,"alpha")
        e._check(dict(**bounds,first=q,second=None),bounds,True)
        with self.assertRaises(ValueError):
            e._check(dict(**bounds,first=q,second=q),bounds,True)


@unittest.skipUnless((e.OUT/"manifest.json").exists(),"Full capture required")
class SignedCapture(unittest.TestCase):
    def test_evidence(self):
        data = e.verify()
        self.assertEqual(len(data["months"]),6)
        self.assertEqual([w["reference"]["revision_count"] for w in data["windows"]],[11224929,22006404])
        for record in data["windows"]:
            self.assertEqual(len(record["first"]["rows"]),20)
            self.assertEqual(len(record["second"]["rows"]),20)
            bad = json.loads(json.dumps(record))
            bad["second"]["rows"][0][1] += 1
            with self.assertRaises(ValueError):
                e._check(bad,e.bindings(e.REVIEW,dict(months=record["months"]),AT,"alpha"),True)


if __name__=="__main__":
    unittest.main()
