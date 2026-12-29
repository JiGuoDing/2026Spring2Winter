import unittest
from unified.sec import duckdb
from followup import workflows as w,decline_worker as worker
from followup.decline import CHANNEL,FORTNIGHT,RANK,SCOPE,bindings,SQL,window

P = dict(week_start="2025-01-20")


class Rules(unittest.TestCase):
    def test_publication(self):
        for tool,day in [(CHANNEL,4),(FORTNIGHT,11)]:
            with self.assertRaises(ValueError):
                bindings(tool,P,f"2025-02-{day:02d}T00:59:59+01:00","alpha")
            assert bindings(tool,P,f"2025-02-{day:02d}T00:00:00Z","alpha")["due"]==f"2025-02-{day:02d}"
        with self.assertRaises(ValueError):
            bindings(FORTNIGHT,dict(week_start="2025-02-10"),"2025-02-28T23:59:59Z","alpha")

    def test_access_and_slots(self):
        end = "2025-02-28T23:59:59Z"
        for p in [{},dict(P,ids=[1]),dict(week_start="2025-01-21")]:
            with self.assertRaises(ValueError):
                w.request(CHANNEL,SCOPE,p,end,"alpha","en")
        with self.assertRaises(PermissionError):
            w.prepare(FORTNIGHT,SCOPE,P,end,"unknown")
        with self.assertRaises(ValueError):
            w.prepare(CHANNEL,"other",P,end,"alpha")

    def test_old_parent(self):
        self.assertEqual(len(w.PATHS),34)
        for lang in ("zh","en"):
            args = (SCOPE,P,"2025-02-11T00:00:00Z","alpha",lang)
            parent = w.request(RANK,*args)
            self.assertEqual(parent,w.prior.request(RANK,*args))
            for goal in (CHANNEL,FORTNIGHT):
                req,private = w.request(goal,*args)
                self.assertTrue(req["text"].startswith(parent[0]["text"]))
                self.assertEqual(set(req),{"at","tenant","text","language"})
                self.assertEqual(private["steps"],[RANK,goal])


class Series(unittest.TestCase):
    def setUp(self):
        self.c = duckdb.connect(config={"threads":2})
        self.addCleanup(self.c.close)
        self.c.execute("""CREATE TABLE web AS SELECT 'desktop' AS client,'2024-12-01'::timestamp ready,9 AS page_id,
                        DATE '2024-12-23'+i::int AS day_utc,100-i AS visits FROM range(49) x(i)""")
        self.parent = [[9,1211,483,245,7]]

    def run_sql(self,t,w=None):
        return worker.calculate(self.c,w or window(P["week_start"],t),t,self.parent,
                                SQL[t].read_text(encoding="utf8"),True)["rows"]

    def test_totals(self):
        r, = self.run_sql(FORTNIGHT)
        self.assertEqual(r[2:13],[1211,483,7,7,434,385,343,441,1029,0,0])
        a,b = self.run_sql(CHANNEL)
        self.assertEqual(a[6:],[1211,483,434,-49,343])
        self.assertEqual(b[3:],[0,0,0,None,None,None,None,None])

    def test_missing_or_zero(self):
        self.c.execute("UPDATE web SET visits=0 WHERE day_utc='2025-01-27'")
        self.c.execute("DELETE FROM web WHERE day_utc='2025-02-03'")
        a, = self.run_sql(FORTNIGHT)
        self.assertEqual(a[4:9],[7,6,369,None,473])
        self.assertEqual(a[9:13],[None]*4)
        self.assertEqual(a[13][0],0)
        self.assertIsNone(a[13][7])

    def test_end_run(self):
        self.c.execute("UPDATE web SET visits=130 WHERE day_utc>='2025-01-27'")
        a, = self.run_sql(FORTNIGHT)
        self.assertEqual(a[11:13],[14,14])
        self.assertLess(a[10],0)
        self.c.execute("UPDATE web SET visits=1 WHERE day_utc='2025-02-07'")
        b, = self.run_sql(FORTNIGHT)
        self.assertEqual(b[11:13],[13,2])

    def test_early_or_wrong(self):
        with self.assertRaises(ValueError):
            self.run_sql(FORTNIGHT,window(P["week_start"],CHANNEL))
        self.parent[0][1]+=2
        with self.assertRaises(ValueError):
            self.run_sql(CHANNEL)

    def test_opposing_channels(self):
        self.c.execute("""INSERT INTO web SELECT 'mobile-web',ready,page_id,day_utc,
                     CASE WHEN day_utc>=DATE '2025-01-27' THEN 10 ELSE 0 END FROM web""")
        a,b = self.run_sql(CHANNEL)
        self.assertEqual(a[9],-49)
        self.assertEqual(b[6:],[0,0,70,70,-140])


if __name__=="__main__":
    unittest.main()
