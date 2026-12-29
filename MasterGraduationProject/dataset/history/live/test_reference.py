"""Run from dataset/history with python -B -m unittest live.test_reference."""
from datetime import datetime
import os
from pathlib import Path
import unittest

from expanded.wiki import DEFAULT_ROOT, ENTRIES
from live.reference import Ref, TOKEN_PATH, TOOLS, WINDOWED, _digest, _parameters, _verify_changes


ROOT = Path(os.getenv("UNIFIED_WIKI_ROOT", DEFAULT_ROOT))


class Contracts(unittest.TestCase):
    def test_all_and_only_explicit_relation_tools(self):
        self.assertEqual(len(TOOLS), 17)
        self.assertEqual(TOOLS, {t for t, e in ENTRIES.items() if "tokens" in e["dependencies"]})
        self.assertEqual(WINDOWED, {t for t in TOOLS if "start" in ENTRIES[t]["inputs"]})

    def test_no_future_or_misaligned_visits(self):
        now = datetime(2025, 2, 24)
        good = dict(k=10, start="2025-02-17", split="2025-02-20", stop="2025-02-23")
        for change in (dict(start="2025-02-18", stop="2025-02-24"),
                       dict(stop="2025-02-22"), dict(split="2025-02-21")):
            with self.assertRaises(ValueError):
                _parameters("audience/leader_peers", dict(good, **change), now)
        with self.assertRaises(ValueError):
            _parameters("relations/edge_reach", good, now)

    def test_empty_known_and_unverified_revisions_are_distinct(self):
        # Minimal ledger checks only. These fixture rows never enter a replay.
        t = datetime(2025, 2, 1, 12)
        rows = [(1, 2, t, 1, "known", 50, 0, "body", _digest([]), _digest([])),
                (1, 3, t, 2, "xml_missing", None, None, None, None, None)]
        versions = [[i, r, ts.isoformat(), *rest] for i, r, ts, *rest in rows]
        data = dict(versions=versions, rows=[])
        self.assertEqual(list(_verify_changes(data, rows, {1: 1})),
                         [(t, 2, 1, 50, 0, []), (t, 3, 1, None, None, [])])
        for wrong in (dict(data, versions=versions[:1]),
                      dict(data, rows=[[1, 3, "link", "old", 1, 6]]),
                      dict(data, rows=[[1, 2, "link", "invented", 1, 6]])):
            with self.assertRaises(ValueError):
                list(_verify_changes(wrong, rows, {1: 1}))


@unittest.skipUnless(TOKEN_PATH.is_file() and (ROOT / "bizsource420/pages.parquet").is_file(),
                     "Staged history and extracted revision tokens required")
class RealRevisions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = Ref(ROOT)

    def test_actual_interruption_and_recovery_out_of_order(self):
        # The same three days on either side of the split, only the body changes.
        page = 57307464
        p = dict(k=10, start="2025-02-17", split="2025-02-20", stop="2025-02-23")
        for stamp, known in (("16:44:11", True), ("16:32:56", False), ("16:32:55", True),
                             ("16:44:10", False)):
            at = "2025-02-24T" + stamp + "Z"
            evidence = self.ref.answers("relations/leader_link_evidence", p, at, [page])
            peers = self.ref.answers("audience/leader_peers", p, at, [page])
            counts = self.ref.answers("extended/link_prefix", {"prefix": ""}, at, [page])
            self.assertEqual(evidence, [(page, -137, 68, 0) if known else (page, -137, None, None)])
            self.assertEqual(peers, [(page, -137, 0, 0, 0) if known else (page, -137, None, None, None)])
            self.assertEqual(counts, [(73, 1, 68, 68) if known else (0, 0, 0, 0)])

    def test_scope_before_aggregation_and_ranking(self):
        # Compare specialized reductions with the full business reducers on a
        # small subset including updated pages. No executor results are read.
        r = self.ref
        at = datetime(2025, 2, 14, 12)
        ids = frozenset(i for t, _, i in r.events if t < datetime(2025, 2, 4))
        current = {i: r.initial[i] for i in ids}
        for ts, rev, i in r.events:
            if ts <= at and i in ids:
                current[i] = rev
        parsed = [(i, rev) for i, rev in current.items() if (i, rev) in r.known]
        tokens = [row for pair in parsed for index in (r.category, r.link) for row in index.get(pair, ())]
        pages = [(i, r.titles[i], rev, r.known[i, rev][0]) for i, rev in parsed]
        sources = [(i, rev, None, None, r.known[i, rev][1], "ok") for i, rev in parsed]
        facts = dict(pages=pages, sources=sources, tokens=tokens, traffic=(), edits=(), cells=(), edit_size=())
        graph = dict(pages=[(i, r.titles[i]) for i in ids], checked={i for i, _ in parsed},
                     sources=[(i, "ok") for i, _ in parsed], tokens=[(t[0], t[2], t[3]) for t in tokens],
                     traffic=[row for day, obs in r.traffic.items() if day < at.date() for row in obs
                              if row[0] in ids and day.isoformat() < "2025-02-13"],
                     edits=[(i, t) for i, t in r.edits if t <= at and i in ids])
        p = dict(start="2025-02-07", split="2025-02-10", stop="2025-02-13", k=20, prefix="S",
                 min_members=2, min_edits=1, min_days=2, min_bytes=2048, threshold=5)
        from business.audience.reference import audience_answers
        from business.extended.reference import reduce_facts
        from business.reference import independent
        from business.relations.reference import relation_answers
        expected = {**independent(facts, p), **reduce_facts(facts, p),
                    **audience_answers(graph, p), **relation_answers(graph, p)}
        for tool in sorted(TOOLS):
            args = {name: p[name] for name in ENTRIES[tool]["inputs"]}
            self.assertEqual(r.answers(tool, args, at.isoformat() + "Z", ids),
                             expected[tool.split("/")[-1]], tool)


if __name__ == "__main__":
    unittest.main()
