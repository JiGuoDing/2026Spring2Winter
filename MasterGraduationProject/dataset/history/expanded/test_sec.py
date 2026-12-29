"""From dataset/history run python -B -m unittest expanded.test_sec."""
from datetime import date, datetime
import json
from pathlib import Path
import unittest

from expanded.sec import Backend, PORTFOLIOS, OPENING, opening_rosters
from unified.sec import RESULTS, SCRIPTS


class CompanyLists(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Backend()
        cls.addClassCleanup(cls.source.close)
        cls.portable = Backend(portable_dir=SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def test_opening_rosters_and_no_lookahead(self):
        docs = self.source.data[0]
        groups, evidence = opening_rosters([r for r in docs if r[-1] <= OPENING])
        self.assertEqual(groups, self.source.rosters)
        self.assertEqual(evidence, self.source.evidence)
        published = json.loads(Path(__file__).with_name("sec_portfolios.json").read_bytes())
        self.assertEqual(published, dict(freeze=OPENING.isoformat() + "Z", source=self.source.source_sha256,
                                         groups=groups, labels=PORTFOLIOS, evidence=evidence,
                                         sql=self.source.sql_hashes, scoped_sql=self.source.scoped_hashes))
        self.assertEqual({k: len(v) for k, v in groups.items()},
                         dict(all=20, december=17, off_cycle=3, february_release=14,
                              early_release=11, awaiting_update=14))
        self.assertEqual({r["symbol"] for r in evidence if r["cik"] in groups["off_cycle"]},
                         {"STZ", "BBY", "MDT"})
        self.assertEqual(set(groups["december"]) ^ set(groups["off_cycle"]), set(groups["all"]))
        self.assertTrue(set(groups["early_release"]) & set(groups["off_cycle"]))
        # A future filing for a known company and a future-only company change no membership.
        synthetic = [("later", k, "OTHER", date(2025, 1, 1), datetime(2025, 2, 1, 0, 0, 1))
                     for k in [groups["december"][0], "0000000000"]]
        self.assertEqual(opening_rosters(docs + synthetic), (groups, evidence))

    def test_unscoped_legacy_defaults(self):
        report = json.loads((RESULTS / "filing_business_v1.json").read_bytes())["report"]
        for day in report["daily"]:
            for name, signed in day["outputs"].items():
                tool = "filings/" + name
                result = self.source.execute(tool, {}, day["day"] + "T00:00:00Z", "alpha")
                self.assertTrue(result["verified"])
                self.assertEqual(result["sql_sha256"], result["scoped_sql_sha256"])
                self.assertEqual(result["sql_sha256"], report["inputs"]["queries"][name])
                self.assertEqual(result["reference_sha256"], signed["sha256"])
                self.assertEqual(len(result["rows"]), signed["rows"])
                self.assertEqual(result["visible_reports"], day["reports"])

    def test_all_groups_portable_reference_and_snapshot(self):
        self.assertEqual(self.source.rosters, self.portable.rosters)
        for at in ["2025-02-01T00:00:00Z", "2025-02-21T23:59:59Z", "2025-02-28T17:31:00Z"]:
            snapshots = set()
            for key in PORTFOLIOS:
                group = set()
                for tool in self.source.queries:
                    params = dict(portfolio=key)
                    if tool.endswith(("working_capital", "ranked_evidence")):
                        params.update(k=3, report_day="2024-02-03" if key == "off_cycle" else "2024-12-31")
                    if tool.endswith("publication_batches"):
                        params.update(days=1)
                    with self.subTest(at=at, key=key, tool=tool):
                        a = self.source.execute(tool, params, at, "alpha")
                        b = self.portable.execute(tool, params, at, "alpha")
                        for result in [a, b]:
                            self.assertTrue(result["verified"])
                            self.assertEqual(result["sql_calls"], 1)
                            self.assertEqual(result["portfolio_size"], len(self.source.rosters[key]))
                            self.assertEqual(json.loads(json.dumps(result)), result)
                            result.pop("sql_ms")
                        self.assertEqual(a, b)
                        group.add(a["snapshot"])
                        if key != "all":
                            self.assertEqual(a["scope_bindings"]["members"], self.source.rosters[key])
                            self.assertEqual(a["scoped_sql_sha256"], self.source.scoped_hashes[tool])
                self.assertEqual(len(group), 1)
                snapshots.update(group)
            self.assertEqual(len(snapshots), len(PORTFOLIOS))

    def test_members_before_limit_and_no_loss_of_nulls(self):
        at = "2025-02-01T00:00:00Z"
        params = dict(k=20, report_day="2023-12-31")
        tool = "filings/working_capital"
        full = self.source.execute(tool, params, at, "alpha")["rows"]
        group = self.source.rosters["early_release"]
        expected = [r for r in full if r[0] in group][:5]
        self.assertNotEqual(expected, [r for r in full[:5] if r[0] in group])
        top = self.source.execute(tool, dict(params, k=5, portfolio="early_release"), at, "alpha")
        self.assertEqual(top["rows"], expected)
        for key, members in self.source.rosters.items():
            changes = self.source.execute("filings/asset_changes", dict(portfolio=key), at, "alpha")
            self.assertEqual([r[0] for r in changes["rows"]], members)
            self.assertTrue(all(r[-1] is None for r in changes["rows"]))

    def test_scope_expiry_and_invalid_parameters(self):
        at = "2025-02-22T00:00:00Z"
        for key in PORTFOLIOS:
            for tool in self.source.queries:
                declined = self.source.execute(tool, dict(portfolio=key), at, "beta")
                self.assertTrue(declined["verified"])
                self.assertEqual(declined["status"], "denied")
                self.assertEqual((declined["rows"], declined["snapshot"], declined["sql_calls"]), ([], "", 0))
                self.assertNotIn("portfolio_size", declined)
                self.assertNotIn("scope_bindings", declined)
        for params in [{"portfolio": None}, {"portfolio": ["all"]}, {"portfolio": "random"},
                       {"members": ["0000018230"]}, {"tenant": "alpha"}]:
            with self.assertRaises(ValueError):
                self.source.execute("filings/latest_report", params, at, "alpha")

    def test_corrupted_scoping_fails_closed(self):
        tool = "filings/latest_report"
        old = self.source.scoped[tool]
        try:
            self.source.scoped[tool] = old + " LIMIT 1"
            result = self.source.execute(tool, {"portfolio": "december"}, "2025-02-02T03:00:00Z", "alpha")
            self.assertFalse(result["verified"])
            self.assertEqual(result["status"], "unknown")
        finally:
            self.source.scoped[tool] = old


if __name__ == "__main__":
    unittest.main()
