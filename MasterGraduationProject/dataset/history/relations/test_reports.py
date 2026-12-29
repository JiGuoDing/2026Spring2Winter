"""From dataset/history run python -B -m unittest relations.test_reports."""
from collections import Counter
from datetime import date, datetime
import gzip
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from relations import reports as r

OPEN = "2025-02-01T00:00:00Z"
END = "2025-02-28T23:59:59Z"


class TestReports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = r.Backend()
        cls.addClassCleanup(cls.db.close)

    def pair(self, tool, at=END, key="all"):
        args = {"portfolio": key}
        first = self.db.execute(r.PARENTS[tool], args, at, "alpha")
        second = self.db.execute(tool, args, at, "alpha", prior=first)
        self.assertTrue(first["verified"] and second["verified"])
        self.assertEqual(first["snapshot"], second["snapshot"])
        self.assertEqual(second["source_rows_sha256"], first["reference_sha256"])
        selected = [row for row in first["rows"] if tool == r.FLOW or row[-1] is not None]
        self.assertEqual([row[1] for row in second["rows"]], [row[0] for row in selected])
        self.assertEqual(second["sql_calls"], int(bool(selected)))
        self.assertEqual(second["status"], "ok" if selected else "skipped")
        return first, second

    def test_original_xml_matches_fact_projection(self):
        # Compare even reports outside February here, strictly as a source audit.
        evidence = self.db.db.execute("""SELECT f.accession,f.tag,f.start_day,min(try_cast(f.scaled AS HUGEINT))
            FROM fact f JOIN filing a USING(accession)
            WHERE NOT f.has_dimensions AND f.unit='iso4217:USD' AND f.span='duration'
              AND a.period=f.end_day AND f.end_day-f.start_day+1 IN (364,365,366,371)
              AND f.tag IN (?,?,?) GROUP BY f.accession,f.tag,f.start_day
            HAVING count(*)=count(*) FILTER(WHERE f.status='parsed' AND regexp_full_match(f.scaled,'-?[0-9]{1,17}'))
               AND count(DISTINCT try_cast(f.scaled AS HUGEINT))=1""", list(r.FLOW_TAGS)).fetchall()
        expected = {(a, tag, row[0], amount) for a, row in self.db.flows.items()
                    for tag, amount in zip(r.FLOW_TAGS, row[1:], strict=True) if amount is not None}
        self.assertEqual(set(evidence), expected)
        self.assertEqual(len(self.db.flows), 40)
        self.assertEqual(self.db.flow_receipt["complete_reports"], 38)
        self.assertEqual(self.db.flow_receipt["eligible_annual_durations"], {364: 3, 365: 17, 366: 17, 371: 1})

    def test_latest_selection_has_no_fallback_or_lookahead(self):
        for at, expected in ((OPEN, {"pending_correction": 1, "incomplete": 1, "complete": 18}),
                             (END, {"incomplete": 1, "complete": 19})):
            first, second = self.pair(r.FLOW, at)
            self.assertEqual(Counter(row[-1] for row in second["rows"]), expected)
            for src, row in zip(first["rows"], second["rows"], strict=True):
                self.assertEqual(src[3], row[2])
                self.assertLessEqual(src[4], at)
                if src[-1]:
                    self.assertEqual(row[3:], [None]*6 + ["pending_correction"])
                elif row[-1] == "complete":
                    self.assertEqual(row[7], row[4]+row[5])
                    self.assertEqual(row[8], row[7]+row[6])
                else:
                    self.assertIsNone(row[8])

    def test_asset_decomposition_and_unknown_liabilities(self):
        first, empty = self.pair(r.ASSET, OPEN)
        self.assertTrue(first["rows"])
        self.assertEqual((empty["reason"], empty["sql_calls"]), ("no_selected_keys", 0))
        first, second = self.pair(r.ASSET)
        selected = [row for row in first["rows"] if row[-1] is not None]
        self.assertEqual(Counter(row[-1] for row in second["rows"]), {True: 5, False: 5, None: 1})
        periods = {a: (cik, str(end)) for a, cik, _, end, _ in self.db.data[0]}
        for src, row in zip(selected, second["rows"], strict=True):
            self.assertEqual((periods[row[2]], periods[row[3]]), ((src[0], src[1]), (src[0], src[2])))
            if None in row[4:6]:
                self.assertEqual(row[6:], [None]*3)
                continue
            self.assertEqual(row[6], row[4]-row[5])
            self.assertEqual(row[7], (src[5]-row[4])-(src[6]-row[5]))
            self.assertEqual(row[6]+row[7], src[7])
            self.assertEqual(row[-1], row[6]*row[7] < 0)

    def test_scope_authorization_and_receipt_integrity(self):
        for tool in r.TOOLS:
            for key in ("all", "december", "company_cat", "pair_abnb_cat"):
                _, out = self.pair(tool, key=key)
                self.assertEqual(out["scoped_sql_sha256"],
                                 (r.SQL_HASHES if key == "all" else r.SCOPED_HASHES)[tool])
                self.assertEqual(set(r.text(tool, key, {}, END)), {"zh", "en"})
            denied = self.db.execute(tool, {}, "2025-02-22T00:00:00Z", "beta")
            self.assertEqual((denied["status"], denied["sql_calls"], denied["rows"]), ("denied", 0, []))
            first = self.pair(tool)[0]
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

    def test_signed_zero_partial_flows_and_correction_visibility(self):
        now, later = datetime(2025, 2, 2), datetime(2025, 2, 3)
        docs = [("a", "1", "A", date(2024,12,31), now), ("b", "1", "A", date(2023,12,31), now)]
        x, y = r.reference.TAGS[:2]
        known = {("a", x): 10, ("a", y): 4, ("b", x): 10, ("b", y): 4}
        flows = {"a": (date(2024,1,1), 5, -5, None)}
        def check(tool, keys, at):
            return r.recompute(tool, keys, docs, {"a": [later]}, known, flows, at)
        self.assertEqual(check(r.FLOW, [], now), [])
        self.assertEqual(check(r.FLOW, [["1", "a"]], now)[0][-3:], (0, None, "incomplete"))
        self.assertEqual(check(r.FLOW, [["1", "a"]], later)[0][-1], "pending_correction")
        keys = r._keys(r.ASSET, [["1", "2024-12-31", "2023-12-31", False, False, 10, 10, 0]])
        self.assertEqual(check(r.ASSET, keys, now)[0][-3:], (0, 0, False))
        keys[0][-1] = "2"
        with self.assertRaises(ValueError):
            check(r.ASSET, keys, now)


@unittest.skipUnless((r.OUTPUT / "manifest.json").exists(), "Run monthly validation to check receipts")
class TestReceipts(unittest.TestCase):
    def test_inputs_and_outputs(self):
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
        self.assertEqual(len(ids), 4969)
        for tool, s in report["results"].items():
            for name, status in (("verified_sql", "ok"), ("denied", "denied"), ("no_key", "skipped")):
                self.assertEqual(counts[tool, status], s[name])
            self.assertEqual(s["selected_keys"], s["returned_rows"])
            self.assertEqual(s["returned_rows"], sum(report["row_outcomes"][tool].values()))


if __name__ == "__main__":
    unittest.main()
