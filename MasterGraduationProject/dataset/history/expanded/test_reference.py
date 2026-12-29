"""Run from dataset/history with python -B -m unittest expanded.test_reference."""
from collections import Counter
from datetime import datetime, timedelta
import os
from pathlib import Path
import unittest

from expanded.reference import CURRENT, OPENING_ONLY, Reference, _differences
from expanded.wiki import Backend, DEFAULT_ROOT, ENTRIES, profile

ROOT = Path(os.getenv("UNIFIED_WIKI_ROOT", DEFAULT_ROOT))
FIRST = "2025-02-01T00:00:00Z"
LAST = "2025-02-28T23:59:59Z"


class Contracts(unittest.TestCase):
    def test_short_names_unambiguous_and_snapshot_sets_match(self):
        names = {name.split("/")[-1]: profile(name) for name in ENTRIES}
        self.assertEqual(len(names), len(ENTRIES))
        self.assertEqual({name for name, mode in names.items() if mode == "opening"}, OPENING_ONLY)
        self.assertEqual({name for name, mode in names.items() if mode == "arrival"}, CURRENT)

    def test_unknown_pair_and_partial_evidence(self):
        ts = datetime(2025, 1, 23)
        rows = [(1, 2, ts, 1, "paired", 100, 100, None, 3),
                (2, 4, ts, 3, "missing_parent", None, None, None, None)]
        start = ts.date()
        end = start + timedelta(days=1)
        self.assertEqual(_differences(rows, start, end, True),
                         [(1, 1, 1, 0, 0, 0), (2, 1, 0, 1, None, None)])
        self.assertEqual(_differences(rows, start, end, False),
                         [(1, 1, 0, 0, 0, 0, 1, None), (2, 1, 0, 0, 0, 0, 1, None)])
        self.assertEqual(_differences(rows, start - timedelta(days=1), start, True), [])


@unittest.skipUnless((ROOT / "bizsource420/tokens.parquet").is_file(), "provide UNIFIED_WIKI_ROOT")
class ReferenceData(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = Reference(ROOT)
        cls.ids = frozenset({57316762})

    def test_reject_stale_or_future_calendar(self):
        for start, split, stop in (("2025-01-18", "2025-01-25", "2025-02-01"),
                                   ("2025-01-16", "2025-01-23", "2025-01-30"),
                                   ("2025-01-17", "2025-01-25", "2025-01-31")):
            p = dict(start=start, split=split, stop=stop, k=10)
            with self.assertRaises(ValueError):
                self.ref.answers("growth_top", p, FIRST, self.ids)
        with self.assertRaises(ValueError):
            self.ref.answers("extended/daily_coverage", dict(start="2025-02-13", stop="2025-02-27"),
                             LAST, self.ids)

    def test_reverse_replay_and_mutation_of_returned_rows(self):
        p = dict(start="2025-01-19", split="2025-01-26", stop="2025-02-02", k=10, min_edits=3)
        newer = "2025-02-03T22:03:09+08:00"
        earlier = "2025-02-03T14:03:08Z"
        row = self.ref.answers("rank_then_check", p, newer, self.ids)
        self.assertEqual(row[0][3], 217)
        row.clear()
        self.assertEqual(self.ref.answers("rank_then_check", p, earlier, self.ids)[0][3], 219)
        self.assertEqual(self.ref.answers("rank_then_check", p, newer, self.ids)[0][3], 217)

    def test_unknown_revisions_do_not_carry_forward_on_any_affected_page(self):
        unknown = [(ts, i) for ts, _, i, _, n in self.ref.changes if n is None]
        self.assertEqual(len(unknown), 8)
        for ts, page in reversed(unknown):
            rows = self.ref.answers("ref_distribution", dict(threshold=5),
                                    ts.isoformat() + "Z", frozenset({page}))
            self.assertEqual(rows, [("unknown", 1)])

    def test_unrelated_revision_does_not_change_scope(self):
        p = dict(threshold=10)
        ids = frozenset({57290659, 57290682})
        self.assertTrue(ids <= self.ref.pages.keys())
        self.assertFalse(any(i in ids for _, _, i, *_ in self.ref.changes))
        opened = self.ref.answers("ref_distribution", p, FIRST, ids)
        self.assertEqual(self.ref.answers("ref_distribution", p, LAST, ids), opened)
        self.assertEqual(sum(n for _, n in opened), len(ids))


@unittest.skipUnless((ROOT / "bizsource420/tokens.parquet").is_file(), "provide UNIFIED_WIKI_ROOT")
class OrderedMatrix(unittest.TestCase):
    """Regression checks only. These synthetic calls do not enter the workload."""
    def test_all_scopes_and_scripts(self):
        db = Backend(ROOT)
        self.addCleanup(db.close)
        counts = Counter()
        cases = [
            ("2025-02-28T19:45:00Z", dict(width_days=3, k=20, min_days=2, min_members=2,
                                          min_bytes=4096, min_edits=1, prefix="S", threshold=10)),
            ("2025-02-03T14:03:09Z", dict(width_days=7, k=10, min_days=2, min_members=3,
                                          min_bytes=2048, min_edits=3, prefix="A", threshold=5)),
        ]
        self.assertEqual((len(ENTRIES), len(db.groups)), (57, 7))
        for at, values in cases:
            for scope in db.groups:
                for tool, entry in ENTRIES.items():
                    keys = {"width_days" if k in {"start", "stop", "split"} else k for k in entry["inputs"]}
                    with self.subTest(tool=tool, scope=scope, at=at):
                        result = db.execute(tool, {k: values[k] for k in keys}, at, "alpha", scope)
                        self.assertTrue(result["verified"])
                        counts[result["status"]] += 1
                        counts["rows"] += len(result["rows"])
                        counts["contains_null"] += int(result["null_cells"] > 0)
        self.assertEqual(counts, {"ok": 735, "empty": 63, "rows": 17545, "contains_null": 86})


if __name__ == "__main__":
    unittest.main()
