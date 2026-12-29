"""Negative controls for close_workload, with no request generation or file writes."""
import gzip
from datetime import datetime
import unittest

import close_workload as check


class OfflineAuditTests(unittest.TestCase):
    def test_different_catalog_pin(self):
        raw = check.read(check.RESULTS / "duties_distribution.json")
        self.assertEqual(check.check_receipt(raw, 14), check.PIN)
        raw["index"]["data"] += "x"
        with self.assertRaisesRegex(ValueError, "receipt changed"):
            check.check_receipt(raw, 14)

    def test_inconsistent_server_receipt(self):
        raw = check.read(check.RESULTS / "duties_distribution.json")
        raw["receipts"][1]["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "receipt disagreement"):
            check.check_receipt(raw, 14)

    def test_ambiguous_or_external_file(self):
        for filename in ("../README.md", "/x", "C:/other", "a\\b", "./a", "x//y"):
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                check.checked_path(check.ROOT, filename)

    def test_trace_members(self):
        one = gzip.compress(b"1\n" * 128, mtime=0)
        two = gzip.compress(b"2\n", mtime=0)
        blocks = [dict(start=0, count=128, sha256=check.sha(one)),
                  dict(start=128, count=1, sha256=check.sha(two))]
        check.verify_blocks(one + two, blocks, 129)
        for data in (one, two + one, one + two + two, one + gzip.compress(b"3\n", mtime=0)):
            with self.subTest(length=len(data)), self.assertRaises(ValueError):
                check.verify_blocks(data, blocks, 129)

    def test_utc_and_expiry(self):
        with self.assertRaises(ValueError):
            check.instant("2025-03-01T00:00:00Z")
        rules = [("beta", "filings", datetime(2025, 2, 1), datetime(2025, 2, 22))]
        r = dict(tenant="beta", scope="filings")
        t = dict(status="denied", steps=[dict(status="denied", verified=True, verification="tenant_policy",
                 rows=[], columns=[], snapshot="", sql_calls=0)])
        end = check.instant("2025-02-22T00:00:00Z")
        self.assertFalse(check.permission(r, t, end, rules))
        with self.assertRaisesRegex(ValueError, "denial mismatch"):
            check.permission(r, t, check.instant("2025-02-21T23:59:59Z"), rules)
        t["steps"][0]["sql_calls"] = 1
        with self.assertRaisesRegex(ValueError, "data after denial"):
            check.permission(r, t, end, rules)

    def test_parent_context(self):
        parent = dict(id="p", parent=None, at="2025-02-01T23:59:59Z", session="s", user="u", tenant="t",
                      scope="wiki", object="all", language="zh", action="periodic", params={"n": 1},
                      mode="daily", intent="a", steps=["a"], text="test")
        child = dict(parent, id="q", parent="p", at="2025-02-02T00:01:00Z", action="resend")
        check.check_context(child, parent)
        for k, value in (("at", parent["at"]), ("tenant", "x"), ("object", "x"), ("user", "x"),
                         ("params", {"n": True}), ("session", "x"), ("text", "changed")):
            with self.subTest(k=k), self.assertRaises(ValueError):
                check.check_context(dict(child, **{k: value}), parent)
        with self.assertRaises(ValueError):
            check.check_context(child, None)

    def test_consumes_rank_in_order(self):
        first = dict(status="ok", rows=[[4], [2]], reference_sha256="ref", snapshot="v")
        detail = dict(snapshot="v", source_rows_sha256="ref", bindings={"page_ids": [4, 2]})
        check.ordered_input("wiki", first, detail)
        detail["bindings"]["page_ids"].reverse()
        with self.assertRaisesRegex(ValueError, "page order"):
            check.ordered_input("wiki", first, detail)
        first["rows"] = [["c", "version1"]]
        with self.assertRaisesRegex(ValueError, "issuer/report order"):
            check.ordered_input("filings", first, dict(snapshot="v", bindings={"reports": [["c", "version2"]]}))


if __name__ == "__main__":
    unittest.main()
