"""From dataset/history: python -B -m unittest chain.test_wiki."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from chain import wiki
from expanded.wiki import _digest, duckdb, DEFAULT_ROOT
from chain.roster import DEFAULT_ROOT as UNIVERSE_ROOT


DAY = timedelta(days=1)
AT = "2025-02-02T18:00:00Z"
PARAMS = dict(k=10, width_days=7)


class BatchSQL(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(":memory:", config={"threads": 1})
        self.addCleanup(self.db.close)
        self.db.execute("""
            CREATE TABLE traffic(page_id BIGINT, day_utc DATE, visits BIGINT);
            CREATE TABLE edits(page_id BIGINT, rev BIGINT, ts TIMESTAMP, parent BIGINT);
        """)
        lo = date(2025,1,25)
        self.args = dict(start=str(lo),split=str(lo+3*DAY),stop=str(lo+6*DAY),page_ids=[7,2])
        series = {2:[3,6,4,3,8,6], 7:[9,8,9,7,6,6], 9:[2,3,1,100,100,200]}
        visits = {lo+d*DAY: {i:v[d] for i,v in series.items()} for d in range(6)}
        edits = [(7,101,datetime(2025,1,25),100), (7,102,datetime(2025,1,28),101),
                 (7,103,datetime(2025,1,28,10),102), (7,104,datetime(2025,1,31),103)]
        self.db.executemany("INSERT INTO traffic VALUES (?,?,?)",
                            [(i,day,n) for day,counts in visits.items() for i,n in counts.items()])
        self.db.executemany("INSERT INTO edits VALUES (?,?,?,?)",edits)
        self.data = SimpleNamespace(visits=visits,edits=edits)

    def query(self,tool):
        rows = self.db.execute(wiki.SQL[tool],self.args).fetchall()
        self.assertEqual(rows,wiki.reference(self.data,tool,self.args))
        return rows

    def test_position_overrides_id_or_preferred_result(self):
        calendar = self.query("wiki_calendar")
        self.assertEqual([r[1] for r in calendar], [7]*6+[2]*6)
        self.assertEqual([r[3] for r in calendar[:6]], ["prior"]*3+["recent"]*3)
        self.args["page_ids"] = [2]
        self.assertEqual([r[1] for r in self.query("wiki_calendar")], [2]*6)

    def test_earliest_tie_and_all_negative(self):
        first,second = self.query("wiki_contribution")
        self.assertEqual(first,(1,7,date(2025,1,25),date(2025,1,28),-2,-5,0,3))
        self.assertEqual(second,(2,2,date(2025,1,26),date(2025,1,29),2,2,2,0))

    def test_no_edit_and_exclusive_right_bound(self):
        first,second = self.query("wiki_edits")
        self.assertEqual(first,(1,7,1,2,2,datetime(2025,1,25),datetime(2025,1,28,10)))
        self.assertEqual(second,(2,2,0,0,0,None,None))


@unittest.skipUnless(DEFAULT_ROOT.is_dir() and (UNIVERSE_ROOT / "universe_manifest.json").is_file(),
                     "Install the signed page observations for the integration checks")
class VerifiedChains(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = wiki.Backend()
        cls.addClassCleanup(cls.backend.close)

    def test_all_scopes_both_windows_and_non_full_ranks(self):
        self.assertEqual(len(self.backend.groups), 9)
        for scope in self.backend.groups:
            for params in (PARAMS,dict(k=20,width_days=3)):
                with self.subTest(scope=scope,params=params):
                    source = self.backend.execute("growth_top",params,AT,"alpha",scope)
                    ids = [row[0] for row in source["rows"]]
                    if scope == "villages" and params == PARAMS:
                        self.assertEqual(len(ids),9)
                    for tool in wiki.TOOLS:
                        answer = self.backend.execute(tool,params,AT,"alpha",scope,prior=source)
                        self.assertTrue(answer["verified"])
                        self.assertEqual(answer["snapshot"],source["snapshot"])
                        self.assertEqual(answer["sql_calls"],1)
                        self.assertEqual(answer["columns"],wiki.COLUMNS[tool])
                        self.assertEqual(answer["bindings"]["page_ids"],ids)
                        repeat = 2*params["width_days"] if tool=="wiki_calendar" else 1
                        self.assertEqual([r[1] for r in answer["rows"]], [p for p in ids for _ in range(repeat)])
                        if tool == "wiki_contribution":
                            self.assertEqual([r[4]+r[5] for r in answer["rows"]],[r[3] for r in source["rows"]])

    def test_reject_cross_tenant_and_forged_order(self):
        parent = self.backend.execute("growth_top",PARAMS,AT,"alpha","bot")
        with self.assertRaises(ValueError):
            self.backend.execute("wiki_edits",PARAMS,AT,"beta","bot",prior=parent)
        denied = self.backend.execute("wiki_edits",PARAMS,AT,"gamma","bot",prior=parent)
        self.assertEqual((denied["sql_calls"],denied["status"]),(0,"denied"))
        tampered = parent["rows"][::-1]
        forged = dict(parent,rows=tampered,reference_sha256=_digest(tampered))
        for scope,at,prior in (("bot", AT, forged), ("all", AT, parent),
                               ("bot", "2025-02-03T00:00:00Z", parent), ("bot",AT,None)):
            with self.assertRaises(ValueError):
                self.backend.execute("wiki_calendar",PARAMS,at,"alpha",scope,prior=prior)

    def test_restore_prior_day_and_scope_after_interleaving(self):
        parent = self.backend.execute("growth_top",PARAMS,AT,"beta","people")
        self.backend.execute("growth_top",PARAMS,"2025-02-01T10:00:00Z","alpha","bot")
        r = self.backend.execute("wiki_calendar",PARAMS,AT,"beta","people",prior=parent)
        self.assertEqual(r["rows"][-1][2],"2025-01-31")

    def test_empty_verified_parent_does_not_dispatch(self):
        parent = self.backend.execute("growth_top",PARAMS,AT,"alpha","all")
        empty = dict(parent,status="empty",rows=[],reference_sha256=_digest([]))
        with patch.object(self.backend.base.reference,"answers",return_value=[]), \
             patch.object(self.backend.base,"db",None):
            r = self.backend.execute("wiki_edits",PARAMS,AT,"alpha","all",prior=empty)
        self.assertEqual((r["status"],r["sql_calls"],r["rows"]),("skipped",0,[]))


if __name__ == "__main__":
    unittest.main()
