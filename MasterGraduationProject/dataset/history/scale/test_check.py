"""Run python -B -m unittest scale.test_check from dataset/history."""
from copy import deepcopy
from datetime import date, datetime, timedelta
import unittest
from unittest.mock import patch

from chain import wiki as old_wiki
from chain.test_check import receipt, rehash
from scale import check, finance, wiki
from scale.generate import BRANCHES, CAT, OUT
from unified.sec import SCRIPTS


class PageEvidence(unittest.TestCase):
    def setUp(self):
        lo = date(2025, 1, 25)
        visits = {4: [2, 2, 2, 1, 2, 0], 9: [3, 0, 2, 5, 0, 7], 6: [20, 0, 1, 99, 0, -1]}
        edits = {9: [datetime(2025, 1, 25), datetime(2025, 1, 28), datetime(2025, 1, 28, 1),
                     datetime(2025, 1, 29), datetime(2025, 1, 31)]}
        group = [4, 6, 9]
        self.h = check._digest(group)
        facts = {i: [-1]*8 + v + [-1]*27 for i, v in visits.items()}
        # Only sources are replaced. The actual SQL produces the five detail
        # results and the coordinator uses its own Python reductions.
        for func, data in (("_inputs", ((group, self.h), (facts, edits))), ("_new_ids", group)):
            stub = patch.object(check, func, return_value=data)
            stub.start()
            self.addCleanup(stub.stop)
        check._leaders.cache_clear()
        self.addCleanup(check._leaders.cache_clear)
        db = self.db = check.duckdb.connect(":memory:", config={"threads": 1})
        self.addCleanup(db.close)
        db.execute("CREATE TABLE traffic(page_id BIGINT, day_utc DATE, visits BIGINT)")
        db.execute("CREATE TABLE edits(page_id BIGINT, rev BIGINT, ts TIMESTAMP, parent BIGINT)")
        db.executemany("INSERT INTO traffic VALUES (?, ?, ?)",
                       [(i, lo + timedelta(days=j), n) for i, vs in visits.items()
                        for j, n in enumerate(vs) if n >= 0])
        db.executemany("INSERT INTO edits VALUES (9, ?, ?, NULL)", list(enumerate(edits[9])))

    def sample(self, intent, k=10):
        parent, tool = BRANCHES[intent]
        r = dict(scope="wiki", tenant="alpha", object="cohort", mode="daily", at="2025-02-01T18:00:00Z",
                 steps=[parent, tool], params={"width_days": 3, "k": k}, intent=intent)
        win = dict(start="2025-01-25", split="2025-01-28", stop="2025-01-31")
        meta = dict(host="gpu04", verification="python_input_rows", scope="cohort", scope_size=3,
                    scope_sha256=self.h, snapshot="daily/cohort/2025-02-01", as_of="2025-02-01T00:00:00Z",
                    input_snapshot="wiki-cohort-v1/2025-02-01")
        first = receipt(parent, [[9, 5, 12, 7], [4, 6, 3, -3]], **meta, origin_tenant="alpha",
                        columns=[c["name"] for c in CAT[parent]["outputs"]],
                        bindings=dict(win, k=k), sql_sha256=CAT[parent]["sql_sha256"])
        args = dict(win, page_ids=[9, 4])
        spec = wiki if tool in wiki.TOOLS else old_wiki
        raw = self.db.execute(spec.SQL[tool], args).fetchall()
        detail = receipt(tool, [list(map(check._wire, row)) for row in raw], **meta, bindings=args,
                         source_tool=parent, source_rows_sha256=first["reference_sha256"],
                         columns=spec.COLUMNS[tool], sql_sha256=spec.SQL_HASHES[tool])
        return r, first, detail

    def test_all_page_tools_on_cohort_and_short_rank(self):
        for intent, (source, _) in BRANCHES.items():
            if source == "growth_top":
                with self.subTest(intent=intent):
                    args = self.sample(intent)
                    original = deepcopy(args)
                    self.assertIsNone(check.verify_detail(*args))
                    self.assertEqual(args, original)
        self.assertEqual(check._leaders.cache_info().misses, 1)
        self.assertEqual(check._leaders.cache_info().hits, 4)

    def test_positive_ties_and_edited_dates(self):
        r, first, detail = self.sample("growth_streak_detail")
        self.assertEqual(detail["rows"], [[1, 9, "2025-01-28", "2025-01-28", 1, 2],
                                          [2, 4, None, None, 0, 0]])
        detail["rows"][0][2:] = ["2025-01-30", "2025-01-30", 1, 5]
        rehash(detail)
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)
        r, first, detail = self.sample("growth_edit_overlap")
        self.assertEqual(detail["rows"], [[1, 9, 2, 1, 1, 2, 5], [2, 4, 0, 0, 3, None, -3]])
        detail["rows"][1][-2] = 0
        rehash(detail)
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)

    def test_warm_rank_never_bypasses_contract_and_auth(self):
        check.verify_detail(*self.sample("growth_calendar"))
        r, first, detail = self.sample("growth_edit_overlap", 20)
        check.verify_detail(r, first, detail)
        self.assertEqual(check._leaders.cache_info().hits, 1)
        for step, name, value in ((0, "tenant", "gamma"), (0, "at", "2025-02-02T18:00:00Z"),
                                  (1, "origin_tenant", "beta"), (1, "scope", "universe"),
                                  (2, "scope_sha256", "bad"), (2, "source_rows_sha256", "bad"),
                                  (2, "host", "gpu05"), (2, "verified", 1), (2, "sql_calls", True),
                                  (2, "input_snapshot", "wiki-universe-v1/2025-02-01")):
            data = deepcopy((r, first, detail))
            data[step][name] = value
            with self.assertRaises(ValueError):
                check.verify_detail(*data)
        detail["bindings"]["page_ids"].reverse()
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)
        first["rows"].reverse()
        rehash(first)
        detail["source_rows_sha256"] = first["reference_sha256"]
        detail["rows"].reverse()
        for i, row in enumerate(detail["rows"], 1):
            row[0] = i
        rehash(detail)
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)


class ReportEvidence(unittest.TestCase):
    def test_immediate_predecessor_including_amendment_and_missing_amounts(self):
        docs = [(str(y), "c", "C", date(y, 12, 31), datetime(y+1, 1, 20)) for y in range(2020, 2025)]
        facts = {("2022", "us-gaap:AssetsCurrent"): 7, ("2021", "us-gaap:AssetsCurrent"): 19,
                 ("2021", "us-gaap:LiabilitiesCurrent"): 5, ("2023", "us-gaap:Assets"): 0,
                 ("2023", "us-gaap:Liabilities"): 50}
        rank = [["c", "2023", 11, 2, 9]]
        tool = "filings/capital_change_for_reports"
        for held, suffix in (({"2022"}, [None, None, None]), (set(), [4, None, None])):
            self.assertEqual(check._report_values(tool, rank, docs, held, facts),
                             [["c", "2023", "2022", "2022-12-31", *suffix]])
        self.assertEqual(check._report_values(tool, rank, docs[-2:], set(), facts),
                         [["c", "2023", None, None, None, None, None]])
        self.assertEqual(check._report_values("filings/liquidity_for_reports", rank, docs, set(), facts),
                         [["c", "2023", None, None, 2, 50]])

    @unittest.skipUnless((OUT/"objects.json").is_file() and (SCRIPTS/"portable_staging/filing.parquet").is_file(),
                         "Install the signed observations")
    def test_four_actual_finance_consumers_and_tampered_fields(self):
        db = finance.Backend(SCRIPTS / "portable_staging")
        self.addCleanup(db.close)
        at = "2025-02-28T23:00:00Z"
        p = dict(k=10, report_day="2024-12-31")
        for scope in ("all", "december"):
            parent = "filings/working_capital"
            first = dict(db.execute(parent, dict(p, portfolio=scope), at, "alpha"), tool=parent, host="gpu05")
            keys = [row[:2] for row in first["rows"]]
            for intent, (origin, tool) in BRANCHES.items():
                if origin != parent:
                    continue
                with self.subTest(intent=intent, scope=scope):
                    r = dict(scope="filings", mode="filings", object=scope, at=at, tenant="alpha",
                             steps=[origin, tool], intent=intent, params=p)
                    detail = dict(db.execute(tool, dict(portfolio=scope, reports=keys), at, "alpha"),
                                  tool=tool, host="gpu05")
                    check.verify_detail(r, first, detail)
                    for change in ({"scoped_sql_sha256": "bad"}, {"portfolio_sha256": "bad"},
                                   {"bindings": dict(detail["bindings"], reports=keys[::-1])},
                                   {"bindings": dict(detail["bindings"], tenant="beta")}):
                        with self.assertRaises(ValueError):
                            check.verify_detail(r, first, dict(detail, **change))
                    detail["rows"][0][-1] = -1
                    rehash(detail)
                    with self.assertRaises(ValueError):
                        check.verify_detail(r, first, detail)


if __name__ == "__main__":
    unittest.main()
