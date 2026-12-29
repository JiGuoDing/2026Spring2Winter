"""Run python -B -m unittest briefing.test_filings from dataset/history."""
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from briefing import filings as r

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"
TOOL = r.USABILITY


class TestUsability(unittest.TestCase):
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

    def test_xml_matches_existing_audited_four_balances(self):
        inventory = self.db.receipt
        self.assertEqual(inventory["files"], 40)
        self.assertEqual(inventory["observations"]["inline_numeric"], 79668)
        self.assertEqual(inventory["observations"]["standard"], 70313)
        for (accession, tag), value in self.db.data[-1].items():
            rows = self.db.grouped[accession][tag, "instant"]
            candidates = r.classify(rows)[1]
            self.assertEqual({x[5] for x in candidates}, {value})

    def test_date_scope_and_review_locations(self):
        for at, held in ((OPEN, 1), (END, 0)):
            first, second = self.pair(at)
            self.assertEqual(len(second["rows"]), 20)
            self.assertEqual(sum(row[3]=="pending_correction" for row in second["rows"]), held)
            review_keys = []
            for i, (src, row) in enumerate(zip(first["rows"], second["rows"], strict=True), 1):
                self.assertEqual(i, row[0])
                self.assertLessEqual(src[4], at)
                if src[-1]:
                    self.assertEqual(row[3], "pending_correction")
                    self.assertEqual(row[4:], [None] * (len(r.COUNTS)+1))
                    continue
                self.assertEqual(row[3], "available")
                self.assertEqual(row[5], sum(row[6:13]))
                self.assertLessEqual(row[16], row[6])
                self.assertLessEqual(max(row[13:16]), row[5])
                records = json.loads(row[-1])
                self.assertEqual(len({(x["tag"], x["period_kind"]) for x in records}), sum(row[10:13]))
                for x in records:
                    key = (x["tag"], x["period_kind"])
                    reason, selected = r.classify(self.db.grouped[row[2]][key])
                    self.assertEqual(x["reason"], reason)
                    self.assertIn((True,False,"USD",x["ordinal"],x["context_ref"],x["usd"],x["decimals"]), selected)
                    review_keys.append((row[2],x["ordinal"]))
            self.assertTrue(review_keys)
            self.assertEqual(len(review_keys), len(set(review_keys)))
            self.assertEqual(sum(row[15] or 0 for row in second["rows"]), 24)

    def test_currency_ratio_and_alternate_namespace_prefix(self):
        def unit(measures):
            src = ('<unit xmlns="http://www.xbrl.org/2003/instance" '
                   'xmlns:currency="http://www.xbrl.org/2003/iso4217">' + measures + '</unit>')
            return r._unit_code(r.etree.fromstring(src.encode()))
        usd = "<measure>currency:USD</measure>"
        self.assertEqual(unit(usd), "USD")
        ratio = ("<divide><unitNumerator>" + usd + "</unitNumerator>"
                 "<unitDenominator><measure>shares</measure></unitDenominator></divide>")
        self.assertNotEqual(unit(ratio), "USD")
        self.assertNotEqual(unit("<measure>currency:EUR</measure>"), "USD")

    def test_exclusive_classification_and_unsupported_evidence(self):
        def fact(active=True, dim=False, unit="USD", value=5, decimals="0"):
            return active,dim,unit,1,"A",value,decimals
        alternate = [fact(active=False)]
        self.assertEqual(r.classify(alternate)[0], "other_period_only")
        alternate += [fact(unit="EUR")]
        self.assertEqual(r.classify(alternate)[0], "no_current_usd")
        alternate += [fact(dim=True)]
        self.assertEqual(r.classify(alternate)[0], "dimensional_only")
        chosen = alternate+[fact()]*2
        self.assertEqual(r.classify(chosen), ("usable", [fact()]*2))
        for obj in (None, "-6"):
            self.assertEqual(r.classify(chosen+[fact(decimals=obj)])[0], "precision_mismatch")
        self.assertEqual(r.classify(chosen+[fact(value=6)])[0], "conflict")
        self.assertEqual(r.classify(chosen+[fact(value=None)])[0], "unreadable")
        self.assertEqual(r.recompute([], {}, {}), [])
        missing = r.recompute([["1","A"]], {"A": ("1",False)}, {})[0]
        self.assertEqual(missing[3], "no_standard_facts")
        self.assertTrue(all(x is None for x in missing[4:]))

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

@unittest.skipUnless((r.OUTPUT / "manifest.json").exists(), "Run monthly validation to check receipts")
class TestReceipts(unittest.TestCase):
    def test_rounding_intervals_for_declared_value_disagreements(self):
        # Nearest stated unit, half-unit on each side. This tests compatibility
        # with rounding only, without overriding the stricter extraction rule.
        reports = json.loads((r.OUTPUT / "audit.json").read_bytes())["reachability"]["reports"]
        conflicts = defaultdict(list)
        for doc in reports:
            for record in doc["review"] or []:
                if record["reason"] == "conflict":
                    conflicts[doc["accession"], record["tag"], record["period_kind"]].append(record)
        self.assertEqual(len(conflicts), 10)
        for key, records in conflicts.items():
            self.assertGreater(len({x["decimals"] for x in records}), 1, key)
            low, high = [], []
            for x in records:
                d = x["decimals"]
                radius = 0 if d == "INF" else Fraction(10)**(-int(d))/2
                low.append(x["usd"] - radius)
                high.append(x["usd"] + radius)
            self.assertLess(max(low), min(high), key)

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
        self.assertEqual(scope["states"], {"available":32, "pending_correction":1})
        totals = scope["distinct_report_totals"]
        self.assertEqual(totals["item_count"], sum(totals[k] for k in r.STATES))
        for key in ("mixed_unit", "mixed_period", "mixed_scope", "conflict", "precision_mismatch"):
            self.assertGreater(totals[key], 0)


if __name__ == "__main__":
    unittest.main()
