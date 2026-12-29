"""Small deterministic examples. No live reload required."""
from datetime import date,timedelta
import unittest
from contextlib import closing
from types import SimpleNamespace
from continuation import wiki
from expanded.wiki import duckdb,ENTRIES,_digest
from business.catalog.contract import check_rows


class GrowthTests(unittest.TestCase):
    def setUp(self):
        self.days = [date(2025,1,25)+timedelta(days=i) for i in range(7)]
        # 4 lacks an early day. It can still enter the new ranking.
        self.series = {1:[2,2,2,20,2,2,3], 2:[2,2,2,3,2,2,None],
                       3:[2,2,2,2,2,2,2], 4:[None,2,2,2,2,2,99]}
        self.visits={d:{p:series[j] for p,series in self.series.items() if series[j] is not None}
                     for j,d in enumerate(self.days)}
        self.scope="bot"
        self.params=dict(width_days=3,k=2)
        self.at="2025-02-02T08:10:14Z"
        self.args=dict(start="2025-01-26",split="2025-01-29",stop="2025-02-01",k=2)
        self.previous=[(1,6,24,18),(2,6,7,1)]

    def calculate(self):
        bind=dict(self.args,page_ids=[r[0] for r in self.previous],old_deltas=[r[-1] for r in self.previous])
        with closing(duckdb.connect(config={"threads":1})) as con:
            con.execute("create table traffic(page_id bigint,day_utc date,visits bigint)")
            con.executemany("insert into traffic values (?,?,?)",
                            [(p,d,n) for d,values in self.visits.items() for p,n in values.items()])
            q=con.execute(wiki.SQL[wiki.TOOL],bind)
            rows=q.fetchall()
            check_rows(wiki.SCHEMA,q.description,rows)
            self.assertEqual(rows,wiki.recompute(self.visits,bind,self.previous))
            return rows

    def test_boundary_and_missing(self):
        self.assertEqual(self.calculate(),[(1,1,18,2,20,3,-35,-17,3,3,3,0,"below_cut"),
                                           (2,2,1,2,3,None,None,None,None,3,3,0,"missing_new_day")])

    def test_tie(self):
        self.visits[self.days[-1]][1]=20
        self.previous[0]=(1,6,24,18)
        row=self.calculate()[0]
        self.assertEqual(row[7:],(0,2,3,1,0,"retained"))

    def test_short_list(self):
        self.visits[self.days[-1]].pop(4)
        self.visits[self.days[-1]].pop(3)
        self.assertEqual(self.calculate()[0][-4:],(1,None,None,"retained"))

    def test_wrong_args(self):
        for p in (dict(self.params,page_ids=[3]),dict(self.params,k=True),dict(self.params,width_days=1)):
            with self.assertRaises(ValueError):wiki.text(wiki.TOOL,self.scope,p,self.at)
        with self.assertRaises(ValueError):wiki.text(wiki.TOOL,self.scope,self.params,"2025-02-01T23:59:59Z")

    def test_no_authorization_on_either_day(self):
        engine=wiki.Backend.__new__(wiki.Backend)
        for start,stop in [("2025-02-02","2025-03-01"),("2025-02-01","2025-02-02")]:
            engine.rules=[("alpha","wiki",start,stop)]
            steps=engine.follow(self.scope,self.params,self.at,"alpha")
            self.assertEqual([(x["status"],x["sql_calls"]) for x in steps],[("denied",0)])

    def test_parent_checks(self):
        engine=wiki.Backend.__new__(wiki.Backend)
        engine.rules=[("alpha","wiki","2025-02-01","2025-03-01"),("beta","wiki","2025-02-01","2025-03-01")]
        engine.groups={self.scope:frozenset(self.series)}
        engine.scope_hashes={self.scope:_digest(sorted(self.series))}
        engine.sql_hashes={wiki.PARENT:ENTRIES[wiki.PARENT]["sql_sha256"]}
        engine.reference=SimpleNamespace(answers=lambda *unused:self.previous)
        rows=[list(row) for row in self.previous]
        parent=dict(tool=wiki.PARENT,verified=True,status="ok",columns=["page_id","prior_visits","recent_visits","delta"],
                    origin_tenant="alpha",scope=self.scope,scope_size=4,scope_sha256=engine.scope_hashes[self.scope],
                    sql_sha256=engine.sql_hashes[wiki.PARENT],bindings=dict(start="2025-01-25",split="2025-01-28",stop="2025-01-31",k=2),
                    as_of="2025-02-01T00:00:00Z",snapshot="daily/bot/2025-02-01",rows=rows,reference_sha256=_digest(rows))
        for edit in (dict(origin_tenant="beta"),dict(snapshot="daily/bot/2025-02-02"),
                     dict(rows=rows[::-1],reference_sha256=_digest(rows[::-1])),dict(scope="all")):
            with self.assertRaises(ValueError):
                engine.execute(wiki.TOOL,self.params,self.at,"alpha",self.scope,dict(parent,**edit))


if __name__=="__main__":
    unittest.main()
