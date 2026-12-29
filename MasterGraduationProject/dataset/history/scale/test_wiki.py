"""Small single-connection contract tests. Run python -B -m unittest scale.test_wiki."""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
import unittest

from business.catalog.contract import check_rows
from chain import wiki as chain
from expanded.wiki import _digest, duckdb, ENTRIES, HISTORY
from scale import wiki

DAY = timedelta(days=1)
AT = "2025-02-01T14:00:00Z"
ARGS = dict(width_days=7,k=3)
SCOPE = "cohort"


class TinyReference:
    def __init__(self):
        start = date(2025,1,17)
        gains = {20: [1,1,0,3,4,-1,1], 3: [0,-1,0,-2,0,0,0],
                 8: [1]*7, 11: [-2]*7}
        self.visits = {start+j*DAY: {page: 10+(g[j-7] if j>=7 else 0) for page,g in gains.items()}
                       for j in range(14)}
        self.ids = frozenset(gains)
        times = [(20,24,3),(20,24,5),(20,29,4),(20,30,2),(3,23,22),(3,31,0)]
        times.extend((8,d,9) for d in range(24,31))
        self.edits = [(p,i,datetime(2025,1,d,h),i-1) for i,(p,d,h) in enumerate(times,1)]

    def scope(self,ids):
        assert ids == self.ids
        return self

    def answers(self,tool,args,at,ids):
        assert tool == "growth_top" and self.scope(ids) is self
        rows = []
        for page in ids:
            values = [day[page] for day in self.visits.values()]
            a,b = sum(values[:7]),sum(values[7:])
            rows.append((page,a,b,b-a))
        return sorted(rows,key=lambda row:(-row[3],row[0]))[:args["k"]]


class BatchTests(unittest.TestCase):
    def setUp(self):
        ref = TinyReference()
        db = duckdb.connect(":memory:",config={"threads":1,"memory_limit":"64MB","max_temp_directory_size":"0B"})
        self.addCleanup(db.close)
        db.execute("""
            CREATE TABLE traffic(page_id BIGINT,day_utc DATE,visits BIGINT);
            CREATE TABLE edits(page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT);
        """)
        db.executemany("INSERT INTO traffic VALUES (?,?,?)",
                       [(page,day,n) for day,values in ref.visits.items() for page,n in values.items()])
        db.executemany("INSERT INTO edits VALUES (?,?,?,?)",ref.edits)
        rules = [("alpha","wiki","2025-02-01","2025-03-01")]
        groups = {SCOPE:ref.ids}
        hashes = {SCOPE:_digest(sorted(ref.ids))}
        self.engine = SimpleNamespace(db=db,reference=ref,groups=groups,scope_hashes=hashes,
                                      sql_hashes={"growth_top": ENTRIES["growth_top"]["sql_sha256"]})
        # Exercise real dispatch and real SQL with a tiny cohort, without
        # allocating four full production-sized worker instances in a unit test.
        backend = wiki.Backend.__new__(wiki.Backend)
        backend.base = SimpleNamespace(rules=rules)
        backend.groups,backend.scope_hashes = groups,hashes
        backend.cohort = self.engine
        backend.universe = backend.extra = None
        self.backend = backend
        args = dict(start="2025-01-17",split="2025-01-24",stop="2025-01-31",k=3)
        query = db.execute((HISTORY/"business/growth_top.sql").read_text(encoding="utf8"),args)
        rows = query.fetchall()
        check_rows(ENTRIES["growth_top"],query.description,rows)
        self.assertEqual(rows,ref.answers("growth_top",args,AT,ref.ids))
        self.prior = dict(verified=True,scope=SCOPE,scope_size=len(ref.ids),scope_sha256=hashes[SCOPE],
                          bindings=args,origin_tenant="alpha",as_of="2025-02-01T00:00:00Z",
                          snapshot="daily/cohort/2025-02-01",input_snapshot="test",status="ok",
                          columns=[c[0] for c in query.description],rows=list(map(list,rows)),
                          reference_sha256=_digest(rows),sql_sha256=self.engine.sql_hashes["growth_top"])

    def follow(self, tool):
        result = self.backend.execute(tool,ARGS,AT,"alpha",SCOPE,self.prior)
        self.assertEqual(result["status"],"ok")
        self.assertTrue(result["verified"])
        self.assertEqual(result["sql_calls"],1)
        self.assertEqual(result["snapshot"],self.prior["snapshot"])
        self.assertEqual(result["source_rows_sha256"],self.prior["reference_sha256"])
        self.assertEqual(result["bindings"]["page_ids"],[20,8,3])
        return result["rows"]

    def test_earliest_tie_and_empty_streak(self):
        self.assertEqual(self.follow("wiki_streak"),[
            [1,20,"2025-01-24","2025-01-25",2,2],
            [2,8,"2025-01-24","2025-01-30",7,7],
            [3,3,None,None,0,0]])

    def test_daily_distinct_edits_and_no_observations(self):
        self.assertEqual(self.follow("wiki_edit_overlap"),[
            [1,20,3,2,4,1,8],
            [2,8,7,7,0,7,None],
            [3,3,0,0,7,None,-3]])

    def test_original_three_tools_retain_cohort_order(self):
        for tool in chain.TOOLS:
            rows = self.follow(tool)
            n = 14 if tool=="wiki_calendar" else 1
            self.assertEqual([r[1] for r in rows],[20]*n+[8]*n+[3]*n)

    def test_shifted_or_edited_ranking_rejected(self):
        with self.assertRaises(ValueError):
            self.backend.execute("wiki_streak",ARGS,"2025-02-02T00:00:00Z","alpha",SCOPE,self.prior)
        self.prior["rows"].reverse()
        self.prior["reference_sha256"] = _digest(self.prior["rows"])
        with self.assertRaises(ValueError):
            self.follow("wiki_edit_overlap")

    def test_three_day_boundary(self):
        start = date(2025,1,24)
        self.assertEqual(wiki.longest([0,1,2],start),(start+DAY,start+2*DAY,2,3))
        self.assertEqual(wiki.longest([-1,0,0],start),(None,None,0,0))


if __name__ == "__main__":
    unittest.main()
