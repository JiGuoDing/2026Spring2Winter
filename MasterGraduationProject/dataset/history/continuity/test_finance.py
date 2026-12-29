"""Offline checks against both the v5 trace and the separately signed evidence patch."""
import gzip
import json
import unittest
from collections import defaultdict

from continuity.finance import delta, requests
from continuity.finance_facts import clean, source_bytes, sources
from continuity.finance_sources import HISTORY, OUT, load_sources, missing_targets, pin, predecessor, ready


def rows(name):
    with gzip.open(OUT / name) as stream:
        return [json.loads(line) for line in stream]


class HistoricalBalances(unittest.TestCase):
    def test_sources_and_codes(self):
        summary = json.loads((OUT / "summary.json").read_bytes())
        for base, key in ((OUT, "files"), (HISTORY, "code"), (HISTORY.parent, "input_sha256")):
            for path, expected in summary[key].items():
                pin(base / path, expected)
        stamps = sources({}, missing_targets())
        self.assertEqual(len(stamps), 15)
        for acc, stamp in stamps.items():
            self.assertGreater(len(source_bytes(acc, stamp)), 10_000)
            self.assertTrue(stamp["url"].startswith("https://www.sec.gov/Archives/edgar/data/"))

    def test_predecessor_skips_future_only_and_preserves_nulls(self):
        current = dict(cik="x", accession="a", period="2024-12-31", ready="2025-01-01T00:00:00Z")
        earlier = dict(current, accession="b", period="2021-12-31")
        nearest = dict(current, accession="c", period="2022-12-31")
        future = dict(current, accession="d", period="2023-12-31", ready="2025-02-02T00:00:00Z")
        other = dict(future, cik="y", ready="2025-01-01T00:00:00Z")
        pool = dict(enumerate([current, earlier, nearest, future, other]))
        self.assertEqual(predecessor(pool, current, "2025-02-01T23:59:59Z"), nearest)
        self.assertEqual(predecessor(pool, current, "2025-02-02T00:00:00Z"), future)
        self.assertEqual(ready("2025-02-01T00:00:00Z"), "2025-02-02T00:00:00Z")
        self.assertEqual(delta((100, 100), (None, 30)), [None, 70, None])
        self.assertEqual(clean([7, 7]), (7, "known"))
        for values in ([], [1, None], [1, 0]):
            self.assertIsNone(clean(values)[0])

    def test_alignment_exact_amounts_and_comparatives(self):
        old = requests()
        items = rows("requests.jsonl.gz")
        self.assertEqual(len(items), 253)
        lines = defaultdict(list)
        for line in rows("rows.jsonl.gz"):
            lines[line["id"]].append(line)
        self.assertEqual(len(lines), 234)
        totals = [0]*5
        _, annual, amendments = load_sources()
        for rec, frozen in zip(items, old, strict=True):
            self.assertEqual((rec["id"], rec["status"]), (frozen["id"], frozen["trace"]["status"]))
            if rec["status"] != "ok":
                self.assertNotIn(rec["id"], lines)
                continue
            original = frozen["trace"]["steps"][1]["rows"]
            new = lines[rec["id"]]
            self.assertEqual(len(new), rec["complete_rows"])
            totals[0] += not rec["original_rows_with_amounts"]
            totals[1] += rec["rank_would_change_if_expanded"]
            for position, (row, base) in enumerate(zip(new, original, strict=True), 1):
                self.assertEqual([row["cik"], row["accession"]], base[:2])
                self.assertEqual(position, row["position"])
                self.assertEqual(row["old_changes"], base[4:])
                prior = annual[row["prior_accession"]]
                self.assertLessEqual(prior["ready"], rec["at"])
                self.assertLess(prior["period"], row["period"])
                self.assertFalse(any(m["ready"] <= rec["at"] for m in amendments.get(
                    (row["cik"], prior["period"]), [])))
                self.assertNotIn(None, row["changes"])
                self.assertEqual(row["changes"], delta(row["current"], row["prior_original"]))
                self.assertEqual(row["comparative_changes"], delta(row["current"], row["prior_comparative"]))
                if base[2] is None:
                    totals[2] += 1
                else:
                    self.assertEqual(base[2:], [row["prior_accession"], row["prior_period"], *row["changes"]])
                totals[3] += 1
                if row["difference"]:
                    self.assertEqual(row["accession"], "0000064803-24-000007")
                    self.assertEqual(row["changes"][2]-row["comparative_changes"][2], 266_000_000)
                    totals[4] += 1
        self.assertEqual(totals, [144, 89, 1123, 1501, 6])


if __name__ == "__main__":
    unittest.main()
