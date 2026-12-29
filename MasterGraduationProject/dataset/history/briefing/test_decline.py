"""Proof, units, missingness, access, horizon changes and catalog checks."""
from datetime import date,datetime
from itertools import combinations_with_replacement
from unittest import TestCase
from unittest.mock import patch
from unified.sec import duckdb
from briefing import workflows as w
from briefing import decline as m
from briefing import decline_worker as worker
from briefing.catalog import build,OUT

AT = "2025-02-03T23:59:59Z"
START = date(2024,12,23)
CLOCK = datetime(2025,2,1)


class Decline(TestCase):
    def test_bound_and_tie(self):
        for a,b,c,d in combinations_with_replacement(range(9),4):
            self.assertGreaterEqual(2*(a+b+c+d),3*(b+c))
        self.assertFalse(worker.certify([[1,20,0,20,7]]*20,30))
        self.assertTrue(worker.certify([[1,20,0,20,7]]*20,29))
        self.assertFalse(worker.certify([[1,20,0,20,7]]*19,29))
        self.assertEqual(worker.envelope([1]*7+[3]*7+[8]*7+[2]*7),35)
        self.assertIsNone(worker.envelope([None]+[0]*27))

    def test_calendar(self):
        self.assertEqual(m.span(date(2025,2,3))["start"],"2024-12-23")
        self.assertEqual(m.span(date(2025,2,4))["stop"],"2025-02-03")
        self.assertEqual(len(m.payload("both")["views"]),63)
        self.assertIn("2025-01-26",m.text(m.RANK,{},AT,"alpha")["zh"])

    def test_channels(self):
        # Historical daily totals always 50. Equal totals must use weeks 2 and 3,
        # whose desktop baseline is (3+8)/2. A missing channel stays null.
        rows = []
        for page in (9,8,3,4,5,10,0,-1,None):
            for j in range(35):
                dt = START+j*m.DAY
                if page==3 and j==11:
                    continue
                current = j>=28
                desktop = 10 if current else (1,3,8,40)[j//7]
                total = 50 if not current else (60 if page in (4,5) and j<31 else 20)
                if page==5 and j==30:
                    total = 20
                if page==10 and j==9:
                    rows.append([page,dt,total,"mobile-web",CLOCK])
                else:
                    rows.extend(([page,dt,desktop-1,"desktop",CLOCK],[page,dt,1,"desktop",CLOCK],
                                 [page,dt,total-desktop,"mobile-web",CLOCK]))
                rows.extend(([page,dt,200,"desktop",datetime(2025,2,2)],[page,dt,500,"mobile-app",CLOCK]))
        c = duckdb.connect(config=dict(threads=1))
        self.addCleanup(c.close)
        c.execute("create table web(page_id bigint,day_utc date,visits bigint,client varchar,ready timestamp)")
        c.executemany("insert into web values(?,?,?,?,?)",rows)
        sql = m.payload("both")["sql"]
        args = dict(start=START,asof=CLOCK)
        tools,proof = worker.run_sql(c,sql,args,True)
        rank,detail = [tools[k]["rows"] for k in m.TOOLS]
        self.assertIsNone(proof["upper"])
        self.assertEqual((rank,detail),worker.summaries(
            [(p,d,k,n) for p,d,n,k,t in rows if t<=CLOCK],START))
        self.assertEqual([r[0] for r in rank],[8,9,10,5])
        self.assertEqual(rank[0],[8,700,140,420,7])
        self.assertEqual(rank[-1][-1],5)
        self.assertEqual(detail[0],[1,8,"desktop",14,7,77,70,-63])
        self.assertEqual(detail[4][3:],[13,7,None,70,None])
        self.assertEqual(m.reconcile(rank,detail),(3,3))
        standalone,_ = worker.run_sql(c,sql,args,False)
        self.assertEqual(set(standalone),{m.RANK})
        self.assertEqual(standalone[m.RANK]["rows"],rank)
        detail[0][-1]+=1
        with self.assertRaises(ValueError):
            m.reconcile(rank,detail)

    def test_cannot_supply_rank(self):
        with patch.object(m,"remote") as api:
            for goal in m.TOOLS:
                with self.assertRaises(PermissionError):
                    w.execute(goal,m.SCOPE,{},AT,"gamma")
                for scope,args in [(m.SCOPE,{"ids":[4]}),("all",{}),(m.SCOPE,{"k":20})]:
                    with self.assertRaises(ValueError):
                        w.execute(goal,scope,args,AT,"alpha")
            api.assert_not_called()
        with patch.object(w.filings,"Backend") as api:
            with self.assertRaises(PermissionError):
                w.execute(w.filings.USABILITY,"all",{},"2025-02-22T12:00:00Z","beta")
            with self.assertRaises(ValueError):
                w.execute(w.filings.USABILITY,"all",{"cik":1},AT,"alpha")
            api.assert_not_called()

    def test_latest_and_fixed_peak_are_distinct(self):
        at = "2025-02-25T00:00:00Z"
        for goal in w.after.TOOLS:
            with self.assertRaises(ValueError):
                w.prepare(goal,m.SCOPE,{"week_start":"2025-02-10"},"2025-02-24T23:59:59Z","alpha")
        now = w.request(w.after.RANK,m.SCOPE,{},at,"alpha","zh")
        fixed = w.request(w.after.RANK,m.SCOPE,w.after.latest(at),at,"alpha","zh")
        self.assertIn("2025-02-17",now[0]["text"])
        self.assertIn("2025-02-10",fixed[0]["text"])
        self.assertNotEqual(now[1],fixed[1])
        self.assertEqual(now,w.prior.request(w.after.RANK,m.SCOPE,{},at,"alpha","zh"))

    def test_retention_and_calendar(self):
        result = build()
        self.assertEqual(result,m.read(OUT))
        self.assertEqual((result["business_sql"],result["count"],result["new_requests"]),(102,50101,0))
        self.assertEqual(result["peak_comparison"]["week_up_last_three_down"],25)
        self.assertEqual(result["paths"][w.after.TOOL]["bilingual_days"],25)
        self.assertEqual(set(result["followups"][m.RANK]),{m.DETAIL})
        self.assertEqual(len(result["paths"]),28)
