"""From dataset/history run python -B -m unittest continuity.test_reports."""
from collections import Counter
import gzip
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from continuity import reports as r
from unified.sec import SCRIPTS

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"


class FilingDetails(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = r.Backend()
        cls.addClassCleanup(cls.db.close)
        cls.portable = r.Backend(SCRIPTS / "portable_staging")
        cls.addClassCleanup(cls.portable.close)

    def pair(self, tool, at=END, params=None, engine=None):
        backend = engine or self.db
        args = params or {}
        first = backend.execute(r.PARENTS[tool], args, at, "alpha")
        second = backend.execute(tool, args, at, "alpha", first)
        self.assertTrue(first["verified"] and second["verified"])
        self.assertEqual(first["snapshot"], second["snapshot"])
        self.assertEqual(first["reference_sha256"], second["source_rows_sha256"])
        self.assertEqual(second["sql_sha256"], r.SQL_HASHES[tool])
        self.assertEqual(second["sql_calls"], int(second["status"] == "ok"))
        return first, second

    def test_visible_batches_half_open_and_corrections(self):
        before = self.pair(r.NOTICES, "2025-02-21T23:59:59Z", dict(days=1))[1]
        after = self.pair(r.NOTICES, "2025-02-22T00:00:00Z", dict(days=1))[1]
        self.assertEqual(len(before["rows"]), 1)
        self.assertEqual(len(after["rows"]), 3)
        self.assertEqual({x[1] for x in after["rows"]}, {"2025-02-22T00:00:00Z"})
        notices = self.pair(r.NOTICES, OPEN, dict(days=300))[1]["rows"]
        corrections = [row for row in notices if row[2] == "amendment"]
        self.assertEqual(len(corrections), 1)
        self.assertEqual(corrections[0][1], "2024-06-06T00:00:00Z")
        self.assertNotEqual(corrections[0][6], corrections[0][7])
        self.assertTrue(all(row[1] <= OPEN and row[-1] >= 0 for row in notices))

    def test_review_selection_and_missing_tags(self):
        for at, n, m in ((OPEN, 9, 6), (END, 97, 8)):
            first, detail = self.pair(r.QUESTIONS, at)
            selected = {(row[0], row[1]): row[4] for row in first["rows"] if row[2] or not row[3]}
            self.assertEqual(Counter((row[1], row[2]) for row in detail["rows"]), selected)
            self.assertEqual(len(detail["rows"]), n)
            self.assertEqual(len({row[4] for row in detail["rows"]}), n)
            self.assertEqual({row[-1] for row in detail["rows"]}, {"unverified"})
            first, gaps = self.pair(r.GAPS, at)
            self.assertEqual(len(gaps["rows"]), m)
            for end, total, held, assets, debt, both in first["rows"]:
                rows = [row for row in gaps["rows"] if row[1] == end]
                self.assertEqual(sum(row[4] for row in rows), held)
                self.assertEqual(sum(not row[5] for row in rows), total-assets)
                self.assertEqual(sum(not row[6] for row in rows), total-debt)
                self.assertEqual(sum(not (row[7] and row[8]) for row in rows), total-both)
            self.assertTrue(all(row[5:] == [False]*4 for row in gaps["rows"] if row[4]))
            self.assertFalse(any(None in row for row in gaps["rows"]))

    def test_portable_scoped_and_denied(self):
        for t in r.TOOLS:
            for group in ("all", "december", "company_cat", "pair_abnb_cat"):
                with self.subTest(tool=t, group=group):
                    p = dict(portfolio=group)
                    a, b = [self.pair(t, END, p, db)[1] for db in (self.db, self.portable)]
                    for result in (a, b):
                        result.pop("sql_ms")
                        self.assertEqual(result["scoped_sql_sha256"],
                                         (r.SQL_HASHES if group == "all" else r.SCOPED_HASHES)[t])
                    self.assertEqual(a, b)
                    self.assertEqual(set(r.text(t, group, {"days": 7}, END)), {"zh", "en"})
            skipped = self.pair(t, OPEN, {"portfolio": "company_cat"})[1]
            self.assertEqual((skipped["status"], skipped["sql_calls"]), ("skipped", 0))
            denied = self.db.execute(t, {}, "2025-02-22T00:00:00Z", "beta")
            self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))

    def test_reject_forgery_and_mismatches(self):
        for t in r.TOOLS:
            first, _ = self.pair(t)
            for fake in (None, dict(first, verified=False), dict(first, rows=first["rows"][::-1]),
                         dict(first, rows=first["rows"][:-1]), dict(first, portfolio="off_cycle"),
                         dict(first, sql_sha256="0"*64), dict(first, snapshot="old")):
                with self.assertRaises(ValueError):
                    self.db.execute(t, {}, END, "alpha", fake)
            for p, at, tenant in (({}, END, "gamma"), ({}, OPEN, "alpha"),
                                  ({"portfolio":"company_cat"}, END, "alpha"),
                                  ({r.KEYS[t]: []}, END, "alpha")):
                with self.assertRaises(ValueError):
                    self.db.execute(t, p, at, tenant, first)
            with patch.object(r, "recompute", return_value=[]):
                mismatch = self.db.execute(t, {}, END, "alpha", first)
            self.assertEqual((mismatch["status"], mismatch["verified"]), ("unknown", False))


@unittest.skipUnless((r.OUTPUT / "manifest.json").exists(), "Run the monthly audit to check receipts")
class Receipts(unittest.TestCase):
    def test_output_consistency(self):
        manifest = json.loads((r.OUTPUT / "manifest.json").read_bytes())
        for name, sig in manifest["files"].items():
            self.assertEqual(sha256((r.OUTPUT / name).read_bytes()).hexdigest(), sig)
        for name, sig in manifest["inputs"].items():
            self.assertEqual(sha256((r.HERE.parent / name).read_bytes()).hexdigest(), sig)
        summary = json.loads((r.OUTPUT / "audit.json").read_bytes())
        self.assertTrue(summary["parent_reexecuted"])
        self.assertFalse(summary["request_stream_modified"])
        with gzip.open(r.OUTPUT / "checks.jsonl.gz", "rb") as stream:
            checks = [json.loads(line) for line in stream]
        self.assertEqual(len(checks), len({c["id"] for c in checks}))
        self.assertEqual(len(checks), 6146)
        for t, s in summary["results"].items():
            subset = [c for c in checks if c["detail"] == t]
            self.assertTrue(all(c["verified"] and c["parent"] == r.PARENTS[t] for c in subset))
            self.assertEqual(len(subset), s["requests"])
            self.assertEqual(sum(c["rows"] for c in subset), s["returned_rows"])
            self.assertEqual(sum(c["status"] == "ok" for c in subset), s["verified_sql"])


if __name__ == "__main__":
    unittest.main()
