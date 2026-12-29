"""Real SQL on small hand-checkable calendars; no remote operations."""
import unittest
from unified.sec import duckdb
from revisit import recovery as r,workflows as w
from revisit import recovery_worker as worker

P = dict(week_start="2025-01-20")
NOW = "2025-02-04T00:00:00Z"


class Calendar(unittest.TestCase):
    def test_dates(self):
        args = (r.NEXT,P,"2025-02-03T23:59:59Z","alpha")
        with self.assertRaises(ValueError):
            r.bindings(*args)
        self.assertEqual(r.bindings(r.NEXT,P,NOW,"alpha")["detail_asof"],NOW[:10])
        with self.assertRaises(ValueError):
            r.bindings(r.NEXT,dict(week_start="2025-02-17"),"2025-02-28T23:59:59Z","alpha")
        self.assertEqual(r.bindings(r.HOURS,P,NOW,"alpha")["asof"],"2025-02-01")

    def test_access(self):
        for params in ({},dict(P,ids=[1]),dict(week_start="2025-01-21")):
            with self.assertRaises(ValueError):
                w.prepare(r.HOURS,r.SCOPE,params,NOW,"alpha")
        with self.assertRaises(PermissionError):
            w.prepare(r.HOURS,r.SCOPE,P,NOW,"undefined")
        with self.assertRaises(ValueError):
            w.request(r.NEXT,r.SCOPE,P,NOW,"alpha","unknown")

    def test_parent(self):
        self.assertEqual(len(w.PATHS),31)
        for lang in ("zh","en"):
            a,_ = w.request(r.RANK,r.SCOPE,P,NOW,"alpha",lang)
            b,private = w.request(r.NEXT,r.SCOPE,P,NOW,"alpha",lang)
            self.assertTrue(b["text"].startswith(a["text"]))
            self.assertEqual(private["steps"],[r.RANK,r.NEXT])
            self.assertEqual(set(b),{"tenant","at","language","text"})
            old = (r.RANK,r.SCOPE,{},NOW,"alpha",lang)
            self.assertEqual(w.request(*old),w.prior.request(*old))
            self.assertNotEqual(w.request(*old)[0],a)


class Traffic(unittest.TestCase):
    def setUp(self):
        self.c = duckdb.connect(config={"threads":2})
        self.addCleanup(self.c.close)
        self.c.execute("""CREATE TABLE web AS
            SELECT 'desktop' AS client, '2024-12-01'::TIMESTAMP ready, 9 AS page_id,
                   DATE '2024-12-23'+i::INT AS day_utc, 100-i AS visits,'A'||(100-i) AS hour_code
            FROM range(42) x(i)""")
        self.w = r.WINDOWS[P["week_start"]]
        self.rank = [[9,1211,483,245,7]]
        self.sql = {k:v.read_text(encoding="utf8") for k,v in r.SQL.items()}

    def calc(self):
        return worker.calculate(self.c,self.w,self.rank,self.sql,True)

    def test_signed(self):
        obs = self.calc()
        self.assertEqual(obs[r.HOURS]["rows"],[[1,9,245,0,245,7,"2025-01-20",0,35]])
        self.assertEqual(obs[r.NEXT]["rows"][0][5:10],[434,-49,343,0,0])

    def test_gap_and_observed_zero(self):
        self.c.execute("UPDATE web SET visits=0,hour_code='A0' WHERE day_utc='2025-01-28'")
        self.c.execute("DELETE FROM web WHERE day_utc='2025-01-27'")
        row = self.calc()[r.NEXT]["rows"][0]
        self.assertEqual((row[2],row[5:10],row[-1][:2]),(6,[None]*5,[None,0]))

    def test_gain_midnight(self):
        self.c.execute("UPDATE web SET hour_code='X'||visits WHERE day_utc>='2025-01-20'")
        row = self.calc()[r.HOURS]["rows"][0]
        self.assertEqual(row[2:6],[1211,966,245,7])
        self.assertEqual(row[6:],["2025-01-20",0,179])

    def test_bad_parent_or_clock(self):
        with self.assertRaises(ValueError):
            worker.calculate(self.c,dict(self.w,detail_asof="2025-02-03"),self.rank,self.sql,False)
        with self.assertRaises(ValueError):
            worker.calculate(self.c,self.w,self.rank*2,self.sql,True)
        self.rank[0][1]+=1
        with self.assertRaises(ValueError):
            self.calc()


if __name__=="__main__":
    unittest.main()
