"""From dataset/history run python -B -m unittest revisit.test_return_visit."""
from datetime import date,datetime,time
import unittest
from unittest.mock import patch

from expanded.wiki import duckdb
from revisit import return_visit as rv


class Calendar(unittest.TestCase):
    def test_each_arrival_and_language(self):
        for d in range(1,29):
            at = f"2025-02-{d:02}T00:00:00Z"
            if d<11:
                with self.assertRaises(ValueError):
                    rv.latest(at)
                continue
            expected = dict(week_start=rv.WEEKS[(d-11)//7])
            self.assertEqual(rv.latest(at),expected)
            for tool in rv.TOOLS:
                w = rv.bindings(tool,expected,at,"beta")
                self.assertLessEqual(w["detail_asof"],at[:10])
                self.assertEqual(date.fromisoformat(w["detail_asof"]),date.fromisoformat(w["stop"])+15*rv.DAY)
                questions = rv.text(tool,expected,at,"alpha")
                self.assertEqual(set(questions),{"zh","en"})
                self.assertTrue(all(expected["week_start"] in v for v in questions.values()))
        self.assertEqual(rv.latest("2025-02-25T07:59:59+08:00")["week_start"],rv.WEEKS[1])
        self.assertEqual(rv.latest("2025-02-25T08:00:00+08:00")["week_start"],rv.WEEKS[2])

    @patch.object(rv.after,"execute",side_effect=AssertionError("Unauthorized parent"))
    def test_unavailable_or_untrusted(self,old):
        at = "2025-02-24T23:59:59Z"
        for invalid in ({},{"week_start":"2025-02-03"},{"week_start":"2025-02-10"},
                        {"week_start":"2025-01-21"},{"week_start":"2025-01-20","ids":[11]}):
            with self.assertRaises(ValueError):
                rv.execute(rv.TOOL,invalid,at,"alpha")
        with self.assertRaises(ValueError):
            rv.execute(rv.TOOL,rv.latest(at),at,"alpha","cohort")
        with self.assertRaises(PermissionError):
            rv.execute(rv.TOOL,rv.latest(at),at,"gamma")
        old.assert_not_called()

    @patch.object(rv,"remote",side_effect=AssertionError("Unexpected second query"))
    @patch.object(rv.after,"execute")
    def test_original_route_and_empty(self,old,remote):
        at = "2025-02-12T00:00:00Z"
        params = rv.latest(at)
        old.return_value = dict(first=[],second=[],verified=True,sql_calls=1)
        self.assertIs(rv.execute(rv.RANK,params,at,"alpha"),old.return_value)
        old.assert_called_once_with(rv.RANK,params,at,"alpha",rv.SCOPE)
        skipped = rv.execute(rv.TOOL,params,at,"alpha")
        self.assertEqual(skipped["status"],"empty_parent_skipped")
        self.assertEqual(skipped["sql_calls"],1)
        remote.assert_not_called()


class ThreeWeeks(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE web(page_id BIGINT,day_utc DATE,visits BIGINT,client VARCHAR,ready TIMESTAMP)")
        self.peak = date(2025,1,26)
        self.asof = datetime(2025,2,11)
        self.sql = rv.SQL.read_text(encoding="utf8")

    def add(self,p,omit=()):
        def row(i,n,device="desktop"):
            d = self.peak+i*rv.DAY
            return p,d,n,device,datetime.combine(d+2*rv.DAY,time())
        raw = [row(i,100 if i==-7 else abs(i)) for i in range(-7,0) if i not in omit]
        raw += [row(i,10) for i in range(1,8) if i not in omit]
        raw += [row(i,0 if i==8 else 11) for i in range(8,15) if i not in omit]
        raw += [row(0,10000),row(-8,5000),row(15,5000),row(8,7000,"mobile-app"),row(13,1,"mobile-web")]
        self.db.executemany("INSERT INTO web VALUES (?,?,?,?,?)",raw)

    def calculate(self,ids,at=None):
        rank = [[i,str(self.peak)] for i in ids]
        return rv.worker.calculate(self.db,self.sql,rank,at or self.asof,True)["rows"]

    def test_pairing_real_zero_and_14_day_boundary(self):
        self.add(3)
        row, = self.calculate([3])
        self.assertEqual(row[:13],[1,3,str(self.peak),7,7,7,121,70,67,-51,-54,-3,5])
        self.assertEqual(row[13:],[[6,5,4,3,2,1,100],[10]*7,[0,11,11,11,11,12,11]])
        earlier, = self.calculate([3],datetime(2025,2,10,23,59,59))
        self.assertEqual(earlier[3:13],[7,7,6,121,70,None,-51,None,None,None])
        self.assertIsNone(earlier[-1][-1])

    def test_pairwise_missing_and_no_observations(self):
        self.add(22,omit=[-2])
        self.add(4,omit=[3])
        a,b,c = self.calculate([22,4,19])
        self.assertEqual(a[3:13],[6,7,7,None,70,67,None,None,-3,None])
        self.assertEqual(b[3:13],[7,6,7,121,None,67,None,-54,None,5])
        self.assertEqual(c[3:13],[0,0,0]+[None]*7)
        self.assertEqual(c[13:],[[None]*7]*3)
        self.assertEqual(rv.worker.calculate(self.db,self.sql,[],self.asof,False)["sql_calls"],0)


@unittest.skipUnless((rv.OUT/"manifest.json").is_file(),"Run revisit.return_visit --capture first")
class Evidence(unittest.TestCase):
    def test_signed_outputs_and_old_fields(self):
        data = rv.verify()
        self.assertEqual(len(data["windows"]),3)
        self.assertEqual(len(data["views"]),42)
        report = rv.read(rv.OUT/"report.json")
        self.assertEqual(report["totals"]["total"],60)
        for w in data["windows"]:
            self.assertEqual(len(w["days"]),28)
            check_date = date.fromisoformat(w["span"]["detail_asof"])
            for day in w["days"]:
                self.assertLessEqual(datetime.strptime(day,"%Y%m%d").date()+2*rv.DAY,check_date)
        old = rv.after.verify()
        rank = data["parents"][0]["first"]
        record = data["windows"][0]
        first = old["windows"][0]["tools"][rv.after.TOOL]["reference"]
        first[0][6] += 1
        with self.assertRaises(ValueError):
            rv._check(record["span"],rank,record,first)


if __name__=="__main__":
    unittest.main()
