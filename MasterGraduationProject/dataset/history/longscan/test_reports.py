"""Run python -B -m unittest longscan.test_reports from dataset/history."""
from collections import Counter
from datetime import date
import gzip
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from longscan import reports as r

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"
TOOL = r.COMPARATIVE


class TestComparatives(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = r.Backend()
        cls.addClassCleanup(cls.db.close)

    def pair(self, at=END, portfolio="all"):
        args = {"portfolio": portfolio}
        first = self.db.execute(r.PARENTS[TOOL], args, at, "alpha")
        second = self.db.execute(TOOL, args, at, "alpha", prior=first)
        self.assertTrue(first["verified"] and second["verified"])
        self.assertEqual(first["snapshot"], second["snapshot"])
        self.assertEqual(second["source_rows_sha256"], first["reference_sha256"])
        keys = [[t[0], t[3]] for t in first["rows"]]
        self.assertEqual(second["bindings"]["reports"], keys)
        self.assertEqual([t[1:3] for t in second["rows"]], keys)
        self.assertEqual(second["sql_calls"], int(bool(keys)))
        self.assertEqual(second["status"], "ok" if keys else "skipped")
        return first, second

    def test_original_documents_and_existing_independent_projection(self):
        inventory = self.db.receipt
        self.assertEqual(inventory["files"], 55)
        self.assertEqual(inventory["distinct_us_gaap_tags"], 1300)
        self.assertEqual(inventory["observations"]["inline_numeric"], 111242)
        self.assertEqual(inventory["observations"]["standard_us_gaap_usd"], 33687)
        # Reconcile the overlap against the earlier independent signed four-tag audit.
        for (accession, tag), value in self.db.data[-1].items():
            end = date.fromisoformat(self.db.annual[accession]["period"])
            facts = self.db.grouped[accession, "instant", end, end][tag]
            self.assertEqual({amount for _, amount, _ in facts}, {value})

    def test_prior_period_visibility_and_difference_math(self):
        seen = set()
        for at in (OPEN, END):
            first, second = self.pair(at)
            self.assertEqual(len(second["rows"]), 20)
            for i, (src, row) in enumerate(zip(first["rows"], second["rows"], strict=True), 1):
                self.assertEqual(row[0], i)
                self.assertLessEqual(src[4], at)
                prior = self.db.annual[row[3]]
                self.assertLessEqual(prior["ready"], at)
                self.assertEqual((prior["cik"], prior["period"]), (row[1], row[4]))
                self.assertLess(row[4], src[2])
                self.assertEqual(row[5], row[3] in self.db.dates)
                seen.add(row[8])
                if row[8] != "available":
                    self.assertEqual(row[9:], [None] * 10)
                    continue
                self.assertTrue(row[5] and not row[6] and not row[7])
                self.assertEqual(row[9], row[10] + sum(row[12:17]))
                diff = json.loads(row[-1])
                self.assertEqual(row[11], len(diff))
                self.assertLessEqual(row[11], row[10])
                self.assertLessEqual(row[17], row[10])
                for item in diff:
                    self.assertNotEqual(item["difference_usd"], 0)
                    self.assertEqual(item["difference_usd"], item["comparative_usd"] - item["original_usd"])
        self.assertEqual(seen, {"available", "original_unavailable", "no_eligible_facts", "pending_correction"})

    def test_authorization_scope_and_full_receipt_required(self):
        for key in ("all", "december", "company_cat", "pair_abnb_cat"):
            _, out = self.pair(portfolio=key)
            self.assertEqual(out["scoped_sql_sha256"], (r.SQL_HASHES if key == "all" else r.SCOPED_HASHES)[TOOL])
            self.assertEqual(set(r.text(TOOL, key, {}, END)), {"zh", "en"})
        denied = self.db.execute(TOOL, {}, "2025-02-22T00:00:00Z", "beta")
        self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))
        first = self.pair()[0]
        for fake in (None, dict(first, verified=False), dict(first, rows=first["rows"][::-1]),
                     dict(first, rows=first["rows"][:-1]), dict(first, portfolio="december"),
                     dict(first, sql_sha256="0"*64), dict(first, snapshot="old")):
            with self.assertRaises(ValueError):
                self.db.execute(TOOL, {}, END, "alpha", fake)
        for params, at, tenant in (({}, END, "gamma"), ({}, OPEN, "alpha"),
                                  ({"portfolio": "company_cat"}, END, "alpha"),
                                  ({"reports": []}, END, "alpha")):
            with self.assertRaises(ValueError):
                self.db.execute(TOOL, params, at, tenant, first)
        with patch.object(r, "recompute", return_value=[]):
            bad = self.db.execute(TOOL, {}, END, "alpha", first)
        self.assertEqual((bad["status"], bad["verified"]), ("unknown", False))

    def test_duplicate_conflict_precision_and_missing_values(self):
        x = [(2024, 0, "-6")]
        y = [(2023, 0, "-6")]
        z = [(2023, 30, "-6")]
        self.assertEqual(r._classify(x*2, y), "same")
        self.assertEqual(r._classify(x, z), "different")
        self.assertEqual(r._classify(x, y+z), "conflict")
        self.assertEqual(r._classify(x, [(2023, None, "-6")]), "unreadable")
        for precision in (None, "-5"):
            self.assertEqual(r._classify(x, [(2023, 0, precision)]), "precision_mismatch")
        self.assertEqual(r._classify(x, []), "comparative_only")
        self.assertEqual(r._classify([], y), "original_only")

    def test_no_fallback_over_missing_year_and_correction_visibility(self):
        def annual(acc, year):
            return dict(cik="1", period=f"{year}-12-31", accession=acc, ready=OPEN)
        docs = {k: annual(k, y) for k, y in (("a", 2024), ("b", 2023), ("c", 2022))}
        files = {"a": date(2024,1,1), "c": date(2022,1,1)}
        events = {("1", "2023-12-31"): [{"ready": END}]}
        def check(acc, at):
            return r.recompute([["1", acc]], at, docs, events, files, {})[0]
        self.assertEqual(check("a", OPEN)[3], "b")
        self.assertEqual(check("a", OPEN)[8], "original_unavailable")
        self.assertEqual(check("a", END)[8], "pending_correction")
        self.assertEqual(check("c", END)[8], "no_predecessor")
        self.assertEqual(r.recompute([], END, docs, events, files, {}), [])


@unittest.skipUnless((r.OUTPUT / "manifest.json").exists(), "Run monthly validation to check receipts")
class TestReceipts(unittest.TestCase):
    def test_signed_output_and_every_monthly_context(self):
        manifest = json.loads((r.OUTPUT / "manifest.json").read_bytes())
        self.assertEqual(set(manifest["files"]), {"audit.json", "contracts.json", "checks.jsonl.gz"})
        for key, path in (("files", r.OUTPUT), ("inputs", r.HERE.parent)):
            for name, pin in manifest[key].items():
                self.assertEqual(sha256((path / name).read_bytes()).hexdigest(), pin)
        report = json.loads((r.OUTPUT / "audit.json").read_bytes())
        self.assertTrue(report["parent_reexecuted"])
        self.assertFalse(report["request_stream_modified"])
        counts, ids, times = Counter(), set(), []
        with gzip.open(r.OUTPUT / "checks.jsonl.gz", "rb") as stream:
            for line in stream:
                row = json.loads(line)
                self.assertTrue(row["verified"])
                self.assertNotIn(row["id"], ids)
                ids.add(row["id"])
                counts[row["status"]] += 1
                if row["status"] == "ok":
                    self.assertGreater(row["detail_sql_ms"], 0)
                    times.append(row["detail_sql_ms"])
                else:
                    self.assertIsNone(row["detail_sql_ms"])
        self.assertEqual(len(ids), 2089)
        self.assertEqual(counts, {"ok": 1929, "denied": 160})
        self.assertEqual(r.timing(times), report["sql_timing"]["local_detail"])
        stats = report["results"][TOOL]
        self.assertEqual(stats["selected_keys"], stats["returned_rows"])
        self.assertEqual(stats["returned_rows"], sum(report["row_outcomes"][TOOL].values()))
        scope = report["reachability"]
        self.assertEqual(len(scope["reports"]), 33)
        self.assertEqual(scope["states"]["available"], 26)
        self.assertEqual(scope["distinct_report_totals"]["changed"], sum(scope["difference_editions"].values()))
        # Verify sign, scale, precision and edition on the two independently documented CVS comparisons.
        cvs = next(item for item in scope["reports"] if item["accession"] == "0000064803-24-000007")
        diffs = {d["tag"]: d for d in cvs["differences"] if d["period_kind"] == "instant"}
        for tag, original, comparative in (("AssetsCurrent", 65682000000, 65633000000),
                                            ("LiabilitiesCurrent", 69736000000, 69421000000)):
            record = diffs["us-gaap:" + tag]
            self.assertEqual((record["original_usd"], record["comparative_usd"]), (original, comparative))
            self.assertEqual(record["difference_usd"], comparative - original)
            self.assertEqual((record["decimals"], record["original_edition"],
                              record["comparative_edition"]), ("-6", 2022, 2023))


if __name__ == "__main__":
    unittest.main()
