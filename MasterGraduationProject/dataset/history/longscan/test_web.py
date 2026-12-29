"""Window, scope, cold evidence, stable ordering, proof of exact pruning."""
from datetime import date,datetime,timedelta
from unittest import TestCase
from unittest.mock import patch
from unified.sec import duckdb
from longscan import web,workflows as w
from longscan.site_reference import derive,certify,revisions
from longscan.weekly_plan import rank_sql

AT = "2025-02-03T23:59:59Z"
BEGIN = date(2025,1,13)


class SiteCoverage(TestCase):
    def test_new_week_not_visible_until_tuesday(self):
        actual = [web.span(d)["start"] for d in web.DAYS]
        self.assertEqual(actual,["2025-01-13"]*3 + ["2025-01-20"]*7 + ["2025-01-27"]*7 +
                         ["2025-02-03"]*7+["2025-02-10"]*4)
        a = w.prepare(web.EDIT,web.SCOPE,{},AT,"alpha")
        b = w.prepare(web.EDIT,web.SCOPE,{},"2025-02-04T00:00:00Z","alpha")
        self.assertIn("2025-01-26",a["text"]["en"])
        self.assertIn("2025-02-02",b["text"]["zh"])

    def test_no_queries_for_untrusted_slots(self):
        with patch.object(web,"remote") as remote:
            for tool,scope,args in [(web.EDIT,web.SCOPE,{"ids":[1]}),(web.WEB,"all",{}),
                                    (w.trend.RANK,w.trend.SCOPE,{"k":True}),
                                    (w.reports.COMPARATIVE,"all",{"reports":["test"]})]:
                with self.subTest(name=tool),self.assertRaises(ValueError):
                    w.execute(tool,scope,args,AT,"alpha")
            with self.assertRaises(PermissionError):
                w.execute(web.WEB,web.SCOPE,{},AT,"gamma")
            with self.assertRaises(PermissionError):
                w.execute(w.reports.COMPARATIVE,"all",{},"2025-02-22T00:00:00Z","beta")
            remote.assert_not_called()

    def test_days_and_channels(self):
        rows = [(p,BEGIN+i*web.DAY,"desktop",10+int(i>=7))
                for p in (7,2,3) for i in range(14) if not(p==3 and i==5)]
        ranks,channels = derive(rows,BEGIN)
        self.assertEqual([r[0] for r in ranks],[2,7])
        self.assertEqual(channels[1][3:],[0,None,None,None])
        self.assertEqual(revisions([], [7], BEGIN),[[1,7,0,0,0,None]])
        self.assertFalse(certify(ranks*10,7))
        self.assertTrue(certify(ranks*10,6))

    def test_sql_bounded_and_fallback(self):
        c = duckdb.connect()
        self.addCleanup(c.close)
        q = web.config()["sql"][web.WEB]
        args = dict(start=BEGIN,stop=BEGIN+14*web.DAY,asof=datetime(2025,2,1))
        for gap,method in ((0,"direct_fallback"),(100,"bounded")):
            # More pages than the shortlist. A late visitor must not change the ranking.
            c.execute(f"""create or replace temp table web as select p page_id,
            date '2025-01-13'+d::int day_utc,'desktop' client,timestamp '2025-02-01' ready,
            10+if(d>=7,1+if(p<=20,{gap},0),0) visits from range(1,2054) t(p),range(14) z(d)""")
            c.execute("insert into web values (2053,'2025-01-24','desktop','2025-02-02',5000000)")
            expected = c.execute(q,args).fetchall()
            rows,proof = rank_sql(c,q,args)
            self.assertEqual(proof["method"],method)
            self.assertEqual(rows,expected)
            self.assertEqual([r[0] for r in rows],list(range(1,21)))

    def test_same_private_plan_in_both_languages(self):
        for name in w.NEW:
            scope = web.SCOPE if name in web.COLUMNS else ("all" if name in w.reports.TOOLS else w.trend.SCOPE)
            params = dict(k=20) if name in w.trend.TOOLS else {}
            a,b = [w.request(name,scope,params,AT,"alpha",lang) for lang in ("zh","en")]
            self.assertEqual(a[1],b[1])
            self.assertNotEqual(a[0]["text"],b[0]["text"])
            self.assertEqual(a[1]["steps"],list(w.PATHS[name]))
        self.assertEqual(len(w.PATHS),19)

    def test_signed_windows(self):
        summary = web.verify()
        self.assertEqual(summary["verified_tables"],15)
        self.assertEqual(summary["rows_unique_days"],598106145)
        self.assertEqual(web.read(web.OUT/"report.json"),summary)
