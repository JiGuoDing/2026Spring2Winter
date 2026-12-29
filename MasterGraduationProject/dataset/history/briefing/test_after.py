"""From dataset/history run python -B -m unittest briefing.test_after."""
from datetime import date,datetime,time
import unittest
from unittest.mock import patch

from expanded.wiki import duckdb
from briefing import after as a


class Calendar(unittest.TestCase):
    def test_latest_only_after_full_release(self):
        for day in range(1,29):
            at = f"2025-02-{day:02}T00:00:00Z"
            if day<4:
                with self.assertRaises(ValueError):
                    a.latest(at)
                continue
            index = (day-4)//7
            params = dict(week_start=a.WEEKS[index])
            self.assertEqual(a.latest(at),params)
            for tool in a.TOOLS:
                span = a.bindings(tool,params,at,"alpha")
                self.assertLess(span["parent_asof"],span["detail_asof"])
                self.assertLessEqual(span["detail_asof"],at[:10])
                wording = a.text(tool,params,at,"beta")
                self.assertEqual(set(wording),{"zh","en"})
                self.assertTrue(all(params["week_start"] in text for text in wording.values()))
        self.assertEqual(a.latest("2025-02-11T07:59:59+08:00"),dict(week_start="2025-01-20"))
        self.assertEqual(a.latest("2025-02-11T08:00:00+08:00"),dict(week_start="2025-01-27"))

    @patch.object(a,"_first",side_effect=AssertionError("Unexpected archive query"))
    def test_date_slots_scope_and_access(self,first):
        at = "2025-02-24T23:59:59Z"
        for params in ({},{"week_start":"2025-02-10"},{"week_start":"2025-01-21"},
                       {"week_start":"2025-01-20","ids":[1]},{"week_start":"2025-01-13"}):
            with self.assertRaises(ValueError):
                a.execute(a.TOOL,params,at,"alpha")
        with self.assertRaises(PermissionError):
            a.execute(a.TOOL,a.latest(at),at,"gamma")
        with self.assertRaises(ValueError):
            a.execute(a.TOOL,a.latest(at),at,"alpha","cohort")
        first.assert_not_called()

    @patch.object(a,"remote",side_effect=AssertionError("Unexpected second query"))
    @patch.object(a.peaks,"execute")
    def test_standalone_calls_original_tool(self,old,remote):
        old.return_value = dict(verified=True,first=[[47,"2025-01-23"]],second=[],
                                snapshot="weekly/web_page_ids/2025-01-20/2025-01-27")
        at = "2025-02-28T00:00:00Z"
        result = a.execute(a.RANK,dict(week_start="2025-01-20"),at,"beta")
        old.assert_called_once_with(a.peaks.RANK,{},"2025-02-01T00:00:00Z","beta",a.SCOPE)
        self.assertEqual(result["parent_asof"],"2025-02-01")
        self.assertEqual(result["second"],[])
        remote.assert_not_called()


class Matching(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB",
                                                     "max_temp_directory_size":"0B"})
        self.addCleanup(self.db.close)
        self.db.execute("CREATE TABLE web(page_id BIGINT,day_utc DATE,visits BIGINT,client VARCHAR,ready TIMESTAMP)")
        self.peak = date(2025,1,26)
        self.asof = datetime(2025,2,4)
        self.query = a.SQL.read_text(encoding="utf8")

    def observations(self,ident,omit=()):
        def item(i,n,client="desktop"):
            d = self.peak+i*a.DAY
            return (ident,d,n,client,datetime.combine(d+2*a.DAY,time()))
        raw = [item(i,100 if i==-7 else 0 if i==-1 else abs(i)) for i in range(-7,0) if i not in omit]
        raw += [item(i,10 if i!=7 else 99) for i in range(1,8) if i not in omit]
        raw += [item(0,100000),item(2,20000,"mobile-app"),item(6,1,"mobile-web"),item(-8,30000)]
        self.db.executemany("INSERT INTO web VALUES (?,?,?,?,?)",raw)

    def calculate(self,ids,asof=None):
        rank = [[p,str(self.peak)] for p in ids]
        res = a.worker.calculate(self.db,self.query,rank,asof or self.asof,True)
        return res["rows"]

    def test_match_offsets_and_final_three(self):
        self.observations(28)
        result, = self.calculate([28])
        # Earlier 6,5,4,3,2,0,100 matched to 10,10,10,10,10,11,99.
        self.assertEqual(result,[1,28,str(self.peak),7,7,7,120,160,40,6,18])

    def test_missing_day_is_not_zero(self):
        self.observations(8,omit=[-6])
        self.observations(1,omit=[7])
        early,late,empty = self.calculate([8,1,2])
        self.assertEqual(early[3:],[6,7,6,None,160,None,None,18])
        self.assertEqual(late[3:],[7,6,6,120,None,None,None,None])
        self.assertEqual(empty[3:],[0,0,0,None,None,None,None,None])

    def test_visibility_boundary(self):
        self.observations(8)
        prior, = self.calculate([8],datetime(2025,2,3,23,59,59))
        self.assertEqual(prior[3:],[7,6,6,120,None,None,None,None])
        self.assertEqual(self.calculate([8])[0][4],7)


@unittest.skipUnless((a.OUT/"manifest.json").is_file(),"Run briefing.after --capture first")
class Evidence(unittest.TestCase):
    def test_signed_replay(self):
        data = a.verify()
        self.assertEqual(len(data["windows"]),4)
        self.assertEqual(len(data["views"]),42)
        for first,d in zip(data["parents"],data["windows"],strict=True):
            self.assertEqual([r[1:3] for r in d["tools"][a.TOOL]["rows"]],[r[:2] for r in first["first"]])
            self.assertTrue(all(day<=d["span"]["detail_asof"].replace("-","") for day in d["days"]))


if __name__=="__main__":
    unittest.main()
