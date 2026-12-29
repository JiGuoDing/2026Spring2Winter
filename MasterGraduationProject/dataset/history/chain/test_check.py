"""Run from dataset/history with python -B -m unittest chain.test_check."""
from copy import deepcopy
from datetime import date, datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from chain import check, finance, wiki
from chain.generate import BRANCHES, CAT, OUT
from expanded.wiki import _digest, _wire
from unified.sec import SCRIPTS

AT = "2025-02-01T09:12:11Z"


def receipt(tool, rows, host, verification, **fields):
    return dict(tool=tool, host=host, verification=verification, verified=True, status="ok",
                sql_calls=1, sql_ms=0.25, rows=rows, reference_sha256=_digest(rows),
                null_cells=sum(v is None for row in rows for v in row), **fields)


def rehash(step):
    step["reference_sha256"] = _digest(step["rows"])
    step["null_cells"] = sum(v is None for row in step["rows"] for v in row)


class PageChains(unittest.TestCase):
    def setUp(self):
        self.lo = date(2025, 1, 25)
        self.series = {9: [1, 2, 3, 6, 7, 2], 4: [8, 8, 8, 7, 7, 7], 5: [2]*5+[-1]}
        self.edits = {9: [datetime(2025, 1, 25), datetime(2025, 1, 28),
                          datetime(2025, 1, 28, 2), datetime(2025, 1, 31)]}
        facts = ({i: [-1]*8+v+[-1]*27 for i, v in self.series.items()}, self.edits)
        members = (4, 5, 9)
        for func, result in (("_wiki_facts", facts), ("_revision_times", []),
                             ("_page_scope", (members, _digest(members)))):
            mocked = patch.object(check, func, return_value=result)
            mocked.start()
            self.addCleanup(mocked.stop)

    def sample(self, intent):
        source, tool = BRANCHES[intent]
        r = dict(scope="wiki", mode="daily", object="all", tenant="alpha", at=AT, intent=intent,
                 steps=[source, tool], params=dict(width_days=3, k=10))
        shared = dict(host="gpu04", verification="python_input_rows", scope="all", scope_size=3,
                      scope_sha256=_digest([4, 5, 9]), as_of="2025-02-01T00:00:00Z",
                      input_snapshot="wiki-p325-v2/2025-02-01/revision-events-0", snapshot="daily/all/2025-02-01")
        win = dict(start="2025-01-25", split="2025-01-28", stop="2025-01-31")
        first = receipt(source, [[9, 6, 15, 9], [4, 24, 21, -3]], **shared,
                        columns=[c["name"] for c in CAT[source]["outputs"]],
                        sql_sha256=CAT[source]["sql_sha256"], origin_tenant="alpha", bindings=dict(win, k=10))
        args = dict(win, page_ids=[9, 4])
        raw = SimpleNamespace(visits={self.lo+timedelta(days=i): {k: seq[i] for k, seq in self.series.items()}
                                      for i in range(6)},
                              edits=[(9, j, t, None) for j, t in enumerate(self.edits[9])])
        rows = [list(map(_wire, row)) for row in wiki.reference(raw, tool, args)]
        detail = receipt(tool, rows, **shared, columns=wiki.COLUMNS[tool], sql_sha256=wiki.SQL_HASHES[tool],
                         bindings=args, source_tool=source, source_rows_sha256=first["reference_sha256"])
        return r, first, detail

    def test_order_and_each_result_including_nulls_and_earliest_peak(self):
        for intent in ("growth_calendar", "growth_contribution", "growth_edits"):
            with self.subTest(intent=intent):
                r, first, detail = self.sample(intent)
                original = deepcopy((r, first, detail))
                self.assertIsNone(check.verify_detail(r, first, detail))
                self.assertEqual(original, (r, first, detail))
                if intent == "growth_calendar":
                    # Preserve both period sums but falsify the per-day attribution.
                    detail["rows"][0][-1] += 1
                    detail["rows"][1][-1] -= 1
                elif intent == "growth_contribution":
                    detail["rows"][0][2:4] = ["2025-01-26", "2025-01-29"]
                else:
                    detail["rows"][1][-1] = "2025-01-31T00:00:00Z"
                rehash(detail)
                with self.assertRaises(ValueError):
                    check.verify_detail(r, first, detail)

    def test_forged_short_rank_and_coordinated_changes(self):
        r, first, detail = self.sample("growth_edits")
        first["rows"].pop()
        rehash(first)
        detail["bindings"]["page_ids"].pop()
        detail["rows"].pop()
        detail["source_rows_sha256"] = first["reference_sha256"]
        rehash(detail)
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)

    def test_clock_authorization_scope_provenance_and_type(self):
        for step, key, value in ((0, "tenant", "gamma"), (0, "at", "2025-02-02T00:00:00Z"),
                                 (1, "origin_tenant", "beta"), (1, "verified", 1), (1, "status", "empty"),
                                 (2, "scope_sha256", "bad"), (2, "scope", "people"), (2, "host", "gpu05"),
                                 (2, "source_rows_sha256", "bad"), (2, "input_snapshot", "bad"),
                                 (2, "sql_sha256", "bad"), (2, "reference_sha256", "bad"),
                                 (2, "sql_calls", True), (2, "null_cells", 1), (2, "rows", [])):
            with self.subTest(key=key):
                items = self.sample("growth_calendar")
                items[step][key] = value
                with self.assertRaises(ValueError):
                    check.verify_detail(*items)
        for key, value in (("page_ids", [4, 9]), ("stop", "2025-02-01")):
            r, first, detail = self.sample("growth_calendar")
            detail["bindings"][key] = value
            with self.assertRaises(ValueError):
                check.verify_detail(r, first, detail)


@unittest.skipUnless((OUT/"objects.json").is_file() and (SCRIPTS/"portable_staging/filing.parquet").is_file(),
                     "The signed report and cohort projections are required")
class FilingChains(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = finance.Backend(SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.db.close)

    def sample(self, intent, scope="december"):
        source, tool = BRANCHES[intent]
        p = dict(report_day="2023-12-31", k=5)
        r = dict(scope="filings", mode="filings", object=scope, tenant="beta", at=AT,
                 intent=intent, steps=[source, tool], params=p)
        first = dict(self.db.execute(source, dict(p, portfolio=scope), AT, "beta"), host="gpu05", tool=source)
        args = dict(portfolio=scope, reports=[row[:2] for row in first["rows"]])
        detail = dict(self.db.execute(tool, args, AT, "beta"), host="gpu05", tool=tool)
        return r, first, detail

    def test_real_outputs_and_forged_values_with_valid_row_digests(self):
        for intent in ("filings/capital_balance", "filings/capital_citations"):
            for scope in ("all", "december", "pair_abnb_cat"):
                with self.subTest(intent=intent, scope=scope):
                    r, first, detail = self.sample(intent, scope)
                    check.verify_detail(r, first, detail)
                    if intent.endswith("citations"):
                        detail["rows"][0][2] = int(detail["rows"][0][2])
                    else:
                        detail["rows"][0][2:] = [100, 70, 30]
                    rehash(detail)
                    with self.assertRaises(ValueError):
                        check.verify_detail(r, first, detail)

    def test_issuer_alignment_expiry_and_scope(self):
        r, first, detail = self.sample("filings/capital_balance")
        for field, value in (("scoped_sql_sha256", "bad"), ("scope_bindings", {}),
                             ("portfolio_sha256", "bad"), ("pending_corrections", -1)):
            with self.assertRaises(ValueError):
                check.verify_detail(r, first, dict(detail, **{field: value}))
        with self.assertRaises(ValueError):
            check.verify_detail(dict(r, at="2025-02-22T00:00:00Z"), first, detail)
        for change in (dict(tenant="alpha"), dict(clock="2025-02-01T09:12:12Z"),
                       dict(reports=detail["bindings"]["reports"][::-1])):
            with self.assertRaises(ValueError):
                check.verify_detail(r, first, dict(detail, bindings=dict(detail["bindings"], **change)))
        detail["rows"].reverse()
        rehash(detail)
        with self.assertRaises(ValueError):
            check.verify_detail(r, first, detail)


if __name__ == "__main__":
    unittest.main()
