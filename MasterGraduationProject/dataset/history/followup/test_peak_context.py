"""Run python -B -m unittest followup.test_peak_context from dataset/history."""
from datetime import date,datetime,time
import unittest
from unittest.mock import patch

from expanded.wiki import duckdb
from followup import peak_context as p


class Access(unittest.TestCase):
    def test_calendar_languages(self):
        for j in range(1,29):
            at = f"2025-02-{j:02}T00:00:00Z"
            if j<11:
                with self.assertRaises(ValueError):
                    p.latest(at)
                continue
            params = p.latest(at)
            self.assertEqual(params["week_start"],p.WEEKS[(j-11)//7])
            w = p.bindings(p.TOOL,params,at,"beta")
            self.assertLessEqual(w["detail_asof"],at[:10])
            self.assertEqual(date.fromisoformat(w["detail_asof"]),date.fromisoformat(w["stop"])+15*p.DAY)
            for tool in p.TOOLS:
                prompts = p.text(tool,params,at,"alpha")
                self.assertEqual(set(prompts),{"zh","en"})
                for v in prompts.values():
                    self.assertIn(w["start"],v)
                    if tool==p.TOOL:
                        self.assertIn("28",v)

    @patch.object(p.old,"execute",side_effect=AssertionError("Unexpected connection"))
    def test_policy_before_data(self,rank):
        at = "2025-02-25T07:59:59+08:00"
        for args in ({},dict(week_start="2025-02-03"),dict(week_start="2025-01-21"),
                     dict(week_start=p.WEEKS[0],ids=[1])):
            with self.assertRaises(ValueError):
                p.execute(p.TOOL,args,at,"alpha")
        with self.assertRaises(PermissionError):
            p.execute(p.TOOL,p.latest(at),at,"gamma")
        with self.assertRaises(ValueError):
            p.execute(p.TOOL,p.latest(at),at,"alpha","all")
        rank.assert_not_called()

    @patch.object(p,"remote",side_effect=AssertionError("Unexpected follow-up"))
    @patch.object(p.old,"execute")
    def test_standalone_and_empty(self,rank,detail):
        rank.return_value = dict(first=[],second=[],sql_calls=1,verified=True)
        at = "2025-02-25T00:00:00Z"
        params = p.latest(at)
        self.assertIs(p.execute(p.RANK,params,at,"beta"),rank.return_value)
        rank.assert_called_once_with(p.RANK,params,at,"beta",p.SCOPE)
        self.assertEqual(p.execute(p.TOOL,params,at,"beta")["status"],"empty_parent_skipped")
        detail.assert_not_called()


class MedianCases(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE web(page_id BIGINT,day_utc DATE,visits BIGINT,client VARCHAR,ready TIMESTAMP)")
        self.day = date(2025,1,26)
        self.asof = datetime(2025,2,11)

    def add(self,page,omit=()):
        def row(i,n,client="desktop"):
            day = self.day+i*p.DAY
            return page,day,n,client,datetime.combine(day+2*p.DAY,time())
        obs = [row(-i,[100,1,2,3][(i-1)//7]) for i in range(1,29) if -i not in omit]
        obs += [row(i,0 if i==8 else 3) for i in range(8,15) if i not in omit]
        obs += [row(9,1,"mobile-web"),row(8,1000,"mobile-app"),row(-29,12345),
                row(0,20000),row(7,43210),row(15,50000)]
        self.db.executemany("INSERT INTO web VALUES (?,?,?,?,?)",obs)

    def query(self,ids,at=None):
        return p.worker.calculate(self.db,p.SQL.read_text(encoding="utf8"),
                                  [[i,str(self.day)] for i in ids],at or self.asof,True)["rows"]

    def test_half_units_sign_change_and_zero(self):
        self.add(4)
        row, = self.query([4])
        self.assertEqual(row[:13],[1,4,str(self.day),7,7,7,700,19,35,-681,3,0,6])
        self.assertEqual(row[14],[0,4,3,3,3,3,3])
        self.assertEqual(row[15],[5]*7)
        self.assertEqual(row[16],[[100,1,2,3]]*7)

    def test_incomplete_history_and_unreleased_day(self):
        self.add(9,omit=[-9])
        self.add(2,omit=[-1])
        row,b,empty = self.query([9,2,7])
        self.assertEqual(row[3:13],[7,7,6,700,19,None,-681,None,0,None])
        self.assertEqual(row[16][4],[100,None,2,3])
        self.assertIsNone(row[15][4])
        self.assertEqual(b[3:13],[6,7,6,None,19,None,None,None,None,None])
        self.assertEqual(empty[3:13],[0,0,0]+[None]*7)
        self.assertEqual(empty[-1],[[None]*4]*7)
        earlier, = self.query([9],datetime(2025,2,10,23,59,59))
        self.assertEqual(earlier[4],6)
        self.assertIsNone(earlier[7])
        self.assertIsNone(earlier[14][-1])


@unittest.skipUnless((p.OUT/"manifest.json").exists(),"Run followup.peak_context --capture first")
class Evidence(unittest.TestCase):
    def test_full_release(self):
        data = p.verify()
        self.assertEqual(len(data["windows"]),3)
        self.assertEqual(len(data["views"]),63)
        for parent,obs in zip(data["parents"],data["windows"],strict=True):
            self.assertEqual(len(obs["days"]),47)
            self.assertEqual(len(obs["tools"][p.TOOL]["rows"]),20)
            for day in obs["days"]:
                self.assertLessEqual(datetime.strptime(day,"%Y%m%d").date()+2*p.DAY,
                                     date.fromisoformat(obs["span"]["detail_asof"]))
            self.assertEqual(parent["first"],p.read(p.old.OUT/"measurements.json")["parents"][
                p.WEEKS.index(obs["span"]["start"])]["first"])


if __name__=="__main__":
    unittest.main()
