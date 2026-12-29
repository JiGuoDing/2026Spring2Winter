"""Run from dataset/history with python -B -m unittest chain.test_roster."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from chain import roster
from expanded.wiki_audit import T0, T1, example
from live import roster as previous


def digest(values):
    return sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


@unittest.skipUnless((roster.DEFAULT_ROOT / "universe_manifest.json").exists(), "Missing signed cohort")
class TestUniverse(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = roster.Backend()
        cls.addClassCleanup(cls.engine.close)

    def test_disjoint_rosters(self):
        engine = self.engine
        self.assertEqual(list(engine.groups), ["universe"])
        ids = engine.groups["universe"]
        self.assertEqual(len(ids), 50000)
        self.assertFalse(any(57290653 <= page <= 57354113 for page in ids))
        prior = previous.DEFAULT_ROOT / "objects_pages.parquet"
        old = {page for page, in engine.db.execute("SELECT page_id FROM read_parquet(?)",
                                                   [str(prior)]).fetchall()}
        self.assertEqual(len(old), 50000)
        self.assertTrue(ids.isdisjoint(old))
        self.assertEqual(engine.scope_hashes, {"universe": digest(sorted(ids))})
        self.assertEqual(engine.reference.scope(ids).titles.keys(), ids)
        self.assertEqual(engine.manifest["candidate_checkpoint"], 1428)
        for filename, expected in engine.source_hashes.items():
            location = roster.HISTORY if "/" in filename else previous.DEFAULT_ROOT
            self.assertEqual(sha256((location / filename).read_bytes()).hexdigest(), expected)
        with patch.object(roster, "MANIFEST_SHA256", "0" * 64), self.assertRaises(ValueError):
            roster.Backend()

    def test_daily_query_contracts(self):
        self.assertEqual(set(roster.ENTRIES), set(previous.ENTRIES))
        self.assertEqual(len(roster.ENTRIES), 20)
        for tool, spec in roster.ENTRIES.items():
            for variant, at in enumerate((T0, T1)):
                with self.subTest(tool=tool, at=at):
                    params = example(tool, variant)
                    out = self.engine.execute(tool, params, at, ("alpha", "beta")[variant], "universe")
                    self.assertTrue(out["verified"])
                    self.assertEqual(out["sql_calls"], 1)
                    self.assertEqual(out["sql_sha256"], spec["sql_sha256"])
                    self.assertEqual(out["reference_sha256"], digest(out["rows"]))
                    self.assertEqual(out["status"], "ok" if out["rows"] else "empty")
                    self.assertEqual(out["scope"], "universe")
                    self.assertEqual(out["scope_size"], 50000)
                    self.assertEqual(out["scope_sha256"], self.engine.scope_hashes["universe"])
                    self.assertEqual(out["snapshot"], "wiki-universe-v1/" + at[:10])
                    end = date.fromisoformat(at[:10]) - timedelta(days=1)
                    self.assertEqual(out["bindings"]["stop"], str(end))
                    self.assertEqual(out["bindings"]["start"], str(end-timedelta(days=2*params["width_days"])))
                    self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)

    def test_ordered_parent_rows_and_release_clock(self):
        # Rewind after a later request and confirm the SQL views and the
        # separately decoded input rows agree on the exact parent sequence.
        engine = self.engine
        ids = engine.groups["universe"]
        inputs = engine.reference.scope(ids)
        for at in (T1, "2025-02-01T08:00:00+08:00"):
            result = engine.execute("growth_top", {"k": 10, "width_days": 7}, at, "beta")
            bound = result["bindings"]
            parents = engine.reference.answers("growth_top", bound, at, ids)
            self.assertEqual(result["rows"], [list(r) for r in parents])
            self.assertEqual(len(parents), 10)
            start = date.fromisoformat(bound["start"])
            stop = date.fromisoformat(bound["stop"])
            self.assertEqual(engine.db.execute("SELECT max(day_utc) FROM traffic").fetchone()[0],
                             stop-timedelta(days=1))
            self.assertLess(engine.db.execute("SELECT max(ts) FROM edits").fetchone()[0],
                            datetime.fromisoformat(result["as_of"]).replace(tzinfo=None))
            ordered = [page for page, *_ in parents]
            rows = engine.db.execute("""WITH batch AS (
                SELECT unnest(?::BIGINT[]) page_id, generate_subscripts(?::BIGINT[],1) pos
            ) SELECT pos, page_id, day_utc, visits FROM batch JOIN traffic USING(page_id)
              WHERE day_utc >= ? AND day_utc < ? ORDER BY pos, day_utc""",
                                     [ordered, ordered, start, stop]).fetchall()
            expected = [(j, page, d, inputs.visits[d][page])
                        for j, page in enumerate(ordered, 1)
                        for d in (start+timedelta(days=i) for i in range(14))]
            self.assertEqual(rows, expected)

    def test_scope_and_authorization(self):
        execute = self.engine.execute
        params = {"width_days": 3}
        denied = execute("edit_days", params, T0, "gamma")
        self.assertEqual((denied["status"], denied["scope"], denied["snapshot"], denied["sql_calls"]),
                         ("denied", "universe", "", 0))
        self.assertTrue(denied["verified"])
        self.assertEqual(denied["rows"], [])
        with self.assertRaises(ValueError):
            execute("edit_days", params, T0, "alpha", "extension")
        with self.assertRaises(ValueError):
            execute("rank_then_check", {}, T0, "beta")
        with self.assertRaises(ValueError):
            execute("edit_days", dict(params, stop="2025-02-01"), T0, "beta")
        with self.assertRaises(ValueError):
            execute("edit_days", params, "2025-03-01T00:00:00Z", "alpha")
        with patch.object(self.engine.reference, "answers", return_value=[]):
            bad = execute("edit_days", params, T0, "alpha")
        self.assertEqual((bad["status"], bad["verified"]), ("unknown", False))


if __name__ == "__main__":
    unittest.main()
