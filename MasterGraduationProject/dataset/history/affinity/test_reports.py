"""From dataset/history run python -B -m unittest affinity.test_reports."""
from collections import Counter
from datetime import date, datetime
from fractions import Fraction
from hashlib import sha256
import gzip
import json
import unittest
from unittest.mock import patch

from affinity import reports as r

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"


class TestReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = r.Backend()
        cls.addClassCleanup(cls.db.close)

    def pair(self, tool, params, at=END):
        first = self.db.execute(r.PARENTS[tool], params, at, "alpha")
        second = self.db.execute(tool, params, at, "alpha", prior=first)
        self.assertTrue(first["verified"] and second["verified"])
        self.assertEqual(first["snapshot"], second["snapshot"])
        self.assertEqual(second["source_rows_sha256"], first["reference_sha256"])
        self.assertEqual(len(first["rows"]), len(second["rows"]))
        self.assertEqual(second["sql_calls"], int(bool(first["rows"])))
        self.assertEqual(first["status"] == "empty", second["status"] == "skipped")
        self.assertEqual([row[1] for row in second["rows"]], [row[0] for row in first["rows"]])
        return first, second

    def test_xml_and_projection_across_all_reports(self):
        values = dict.fromkeys(self.db.cash)
        # Source audit only. Visibility and correction holds apply at execution time.
        rows = self.db.db.execute("""SELECT f.accession,min(try_cast(f.scaled AS HUGEINT))
            FROM fact f JOIN filing a USING(accession)
            WHERE NOT f.has_dimensions AND f.unit='iso4217:USD' AND f.span='instant'
              AND a.period=f.start_day AND a.period=f.end_day AND f.tag=?
            GROUP BY f.accession
            HAVING count(*)=count(*) FILTER(WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
               AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1""", [r.CASH]).fetchall()
        values.update(rows)
        self.assertEqual(values, self.db.cash)
        self.assertEqual((len(values), sum(v is not None for v in values.values())), (40, 33))

    def test_reordered_cash_coverage_and_missing_values(self):
        args = {"k": 10, "report_day": "2024-12-31"}
        _, early = self.pair(r.RANK, args, OPEN)
        self.assertEqual([x[5] for x in early["rows"]], [1, None, 2])
        self.assertEqual(early["rows"][1][5:], [None]*3)
        first, late = self.pair(r.RANK, args)
        self.assertEqual([row[:2] for row in first["rows"]], [row[1:3] for row in late["rows"]])
        subset = [row for row in late["rows"] if row[-1] is not None]
        self.assertEqual([row[5] for row in subset], list(range(1, len(subset)+1)))
        ordered = sorted(subset, key=lambda row: (-Fraction(row[3], row[4]), row[1]))
        self.assertEqual([row[6] for row in ordered], list(range(1, len(subset)+1)))
        self.assertEqual(sum(row[-1] for row in subset), 0)
        self.assertTrue(any(row[-1] < 0 for row in subset))

    def test_same_issuer_and_periods(self):
        self.assertEqual(self.pair(r.SHARE, {}, OPEN)[1]["rows"], [])
        first, second = self.pair(r.SHARE, {})
        docs, _, _, known = self.db.data
        periods = {a: (cik, str(end)) for a, cik, _, end, _ in docs}
        self.assertIn("same_direction", {row[-1] for row in second["rows"]})
        self.assertIn("opposite_direction", {row[-1] for row in second["rows"]})
        for parent, result in zip(first["rows"], second["rows"], strict=True):
            cik, new, old, d, _ = parent
            _, _, a, b, num, den, label = result
            self.assertEqual((periods[a], periods[b]), ((cik, new), (cik, old)))
            if label is not None:
                ca, cl = r.reference.TAGS[2:]
                delta = Fraction(known[a, ca], known[a, cl])-Fraction(known[b, ca], known[b, cl])
                self.assertEqual(Fraction(num, den), delta)
                self.assertEqual(label == "opposite_direction", d*delta < 0)

    def test_empty_scopes_denials_and_parent_integrity(self):
        for tool in r.TOOLS:
            self.assertEqual(self.pair(tool, {"portfolio": "company_cat"}, OPEN)[1]["status"], "skipped")
            for key in ("all", "december", "company_cat", "pair_abnb_cat"):
                p = {"portfolio": key}
                _, out = self.pair(tool, p)
                self.assertEqual(out["scoped_sql_sha256"],
                                 (r.SQL_HASHES if key == "all" else r.SCOPED_HASHES)[tool])
                text = r.text(tool, key, p, END)
                self.assertEqual(set(text), {"zh", "en"})
                self.assertFalse(any("{" in phrase for phrase in text.values()))
            denied = self.db.execute(tool, {}, "2025-02-22T00:00:00Z", "beta")
            self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))
            first = self.pair(tool, {})[0]
            for fake in (None, dict(first, verified=False), dict(first, rows=first["rows"][::-1]),
                         dict(first, rows=first["rows"][:-1]), dict(first, portfolio="december"),
                         dict(first, sql_sha256="0"*64), dict(first, snapshot="old")):
                with self.assertRaises(ValueError):
                    self.db.execute(tool, {}, END, "alpha", fake)
            for p, at, tenant in (({}, END, "gamma"), ({}, OPEN, "alpha"),
                                  ({"portfolio": "company_cat"}, END, "alpha"),
                                  ({r.KEYS[tool]: []}, END, "alpha")):
                with self.assertRaises(ValueError):
                    self.db.execute(tool, p, at, tenant, first)
            with patch.object(r, "recompute", return_value=[]):
                bad = self.db.execute(tool, {}, END, "alpha", first)
            self.assertEqual((bad["status"], bad["verified"]), ("unknown", False))

    def test_correction_clock_zero_ties_and_flat_changes(self):
        now, later = datetime(2025, 2, 2), datetime(2025, 2, 3)
        docs = [("a", "2", "A", date(2024,12,31), now), ("b", "1", "B", date(2024,12,31), now),
                ("c", "2", "A", date(2023,12,31), now)]
        ca, cl = r.reference.TAGS[2:]
        known = {("a", ca): 1, ("a", cl): 2, ("b", cl): 4, ("c", ca): 2, ("c", cl): 4}
        def check(t, keys, at):
            return r.recompute(t, keys, docs, {"a": [later]}, known, {"a": 0, "b": 0}, at)
        ids = [["2", "a"], ["1", "b"]]
        self.assertEqual([row[-1] for row in check(r.RANK, ids, now)], [-1, 1])
        with self.assertRaises(ValueError):
            check(r.RANK, ids, later)
        pair = [["2", "2024-12-31", "2023-12-31", "0"]]
        self.assertEqual(check(r.SHARE, pair, now)[0][-1], "both_flat")
        known["a", cl] = 0
        self.assertEqual(check(r.SHARE, pair, now)[0][-3:], (None,)*3)
        self.assertEqual(check(r.RANK, ids, now)[0][-3:], (None,)*3)


@unittest.skipUnless((r.OUTPUT / "manifest.json").exists(), "Run monthly validation for signed receipts")
class TestReceipts(unittest.TestCase):
    def test_verification_digest_and_counts(self):
        manifest = json.loads((r.OUTPUT / "manifest.json").read_bytes())
        for key, path in (("files", r.OUTPUT), ("inputs", r.HERE.parent)):
            for name, pin in manifest[key].items():
                self.assertEqual(sha256((path / name).read_bytes()).hexdigest(), pin)
        report = json.loads((r.OUTPUT / "audit.json").read_bytes())
        self.assertTrue(report["parent_reexecuted"])
        self.assertFalse(report["request_stream_modified"])
        counts, ids = Counter(), set()
        with gzip.open(r.OUTPUT / "checks.jsonl.gz", "rb") as stream:
            for line in stream:
                row = json.loads(line)
                self.assertTrue(row["verified"])
                self.assertNotIn(row["id"], ids)
                ids.add(row["id"])
                counts[row["detail"], row["status"]] += 1
        self.assertEqual(len(ids), 4697)
        for tool, s in report["results"].items():
            for name, status in (("verified_sql", "ok"), ("denied", "denied"), ("no_key", "skipped")):
                self.assertEqual(counts[tool, status], s[name])
            self.assertEqual(s["selected_keys"], s["returned_rows"])
            self.assertEqual(s["returned_rows"], sum(report["row_outcomes"][tool].values()))


if __name__ == "__main__":
    unittest.main()
