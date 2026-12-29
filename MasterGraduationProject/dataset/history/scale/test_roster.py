"""Run from dataset/history with python -B -m unittest scale.test_roster."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from chain import roster as previous, wiki
from expanded.wiki import DEFAULT_ROOT as BASE, HISTORY
from expanded.wiki_audit import T0, T1, example
from live import roster as first
from scale import roster
from scale import wiki as details


def digest(value):
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def read(name):
    return json.loads((HISTORY / "results" / name).read_bytes())


class TestFrame(unittest.TestCase):
    def test_reviewed_roster(self):
        review = read("review_status1524.json")
        frame = read("childguard1524.json")["report"]
        self.assertEqual(review["continuous"], 1524)
        self.assertFalse(review["sample_drawn"])
        self.assertFalse(review["draw_allowed"])
        for receipt in (review, frame):
            self.assertEqual(receipt["combined_sha256"], roster.FRAME_SHA256)
            self.assertEqual(receipt["rows"], 6948818)


@unittest.skipUnless((roster.DEFAULT_ROOT / "universe_manifest.json").exists(), "Missing observation files")
class TestCohort(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = roster.Backend()
        cls.addClassCleanup(cls.engine.close)

    def test_actual_prior_memberships(self):
        old = set()
        for path, n in ((BASE / "bizsource420/pages.parquet", 12596),
                        (first.DEFAULT_ROOT / "objects_pages.parquet", 50000),
                        (previous.DEFAULT_ROOT / "universe_pages.parquet", 50000)):
            rows = self.engine.db.execute("SELECT page_id FROM read_parquet(?)", [str(path)]).fetchall()
            ids = {i for i, in rows}
            self.assertEqual((len(rows), len(ids)), (n, n))
            self.assertTrue(old.isdisjoint(ids))
            old.update(ids)
        self.assertEqual(len(old), 112596)
        self.assertEqual(list(self.engine.groups), ["cohort"])
        ids = self.engine.groups["cohort"]
        self.assertEqual(len(ids), 50000)
        self.assertTrue(old.isdisjoint(ids))
        self.assertEqual(self.engine.reference.scope(ids).titles.keys(), ids)
        self.assertEqual(self.engine.scope_hashes, {"cohort": digest(sorted(ids))})
        self.assertEqual(self.engine.manifest["candidate_checkpoint"], 1524)
        self.assertEqual(self.engine.manifest["source"]["spec"]["frame"], roster.FRAME_SHA256)
        for key, expected in self.engine.source_hashes.items():
            source = HISTORY if "/" in key else first.DEFAULT_ROOT
            self.assertEqual(sha256((source / key).read_bytes()).hexdigest(), expected)
        with patch.object(roster, "MANIFEST_SHA256", previous.MANIFEST_SHA256), self.assertRaises(ValueError):
            roster.Backend()
        spec = self.engine.manifest["source"]["spec"]
        with self.assertRaises(ValueError):
            roster._check_previous(self.engine.db, dict(spec, second_ids=spec["prior_ids"]), {})

    def test_all_daily_queries(self):
        self.assertEqual(len(roster.ENTRIES), 20)
        self.assertEqual(set(roster.ENTRIES), set(first.ENTRIES))
        for tool, entry in roster.ENTRIES.items():
            for variant, at in enumerate((T0, T1)):
                with self.subTest(tool=tool, at=at):
                    params = example(tool, variant)
                    out = self.engine.execute(tool, params, at, ("alpha", "beta")[variant], "cohort")
                    self.assertTrue(out["verified"])
                    self.assertEqual(out["sql_calls"], 1)
                    self.assertEqual(out["sql_sha256"], entry["sql_sha256"])
                    self.assertEqual(out["status"], "ok" if out["rows"] else "empty")
                    self.assertEqual(out["reference_sha256"], digest(out["rows"]))
                    self.assertEqual(out["scope"], "cohort")
                    self.assertEqual(out["scope_size"], 50000)
                    self.assertEqual(out["scope_sha256"], self.engine.scope_hashes["cohort"])
                    self.assertEqual(out["snapshot"], "wiki-cohort-v1/" + at[:10])
                    stop = date.fromisoformat(at[:10]) - timedelta(days=1)
                    self.assertEqual(out["bindings"]["stop"], str(stop))
                    self.assertEqual(out["bindings"]["start"], str(stop-timedelta(days=2*params["width_days"])))
                    self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)

    def test_chained_queries_and_clock_rewind(self):
        db = self.engine.db
        src = self.engine.reference.scope(self.engine.groups["cohort"])
        for at in (T1, "2025-02-01T08:00:00+08:00"):
            parent = self.engine.execute("growth_top", {"width_days": 7, "k": 10}, at, "alpha")
            args = {k: parent["bindings"][k] for k in ("start", "split", "stop")}
            args["page_ids"] = [row[0] for row in parent["rows"]]
            self.assertEqual(len(args["page_ids"]), 10)
            visible = db.execute("SELECT max(day_utc) FROM traffic").fetchone()[0]
            self.assertEqual(visible, date.fromisoformat(args["stop"])-timedelta(days=1))
            self.assertLess(db.execute("SELECT max(ts) FROM edits").fetchone()[0],
                            datetime.fromisoformat(parent["as_of"]).replace(tzinfo=None))
            for family in (wiki, details):
                for tool, sql in family.SQL.items():
                    with self.subTest(at=at, tool=tool):
                        rows = db.execute(sql, args).fetchall()
                        self.assertEqual(rows, family.reference(src, tool, args))
                        self.assertEqual(list(dict.fromkeys(r[1] for r in rows)), args["page_ids"])

    def test_authorization_and_rejection(self):
        run = self.engine.execute
        params = {"width_days": 3}
        denied = run("edit_days", params, T0, "gamma")
        self.assertEqual((denied["status"], denied["scope"], denied["snapshot"], denied["sql_calls"]),
                         ("denied", "cohort", "", 0))
        self.assertTrue(denied["verified"])
        for scope in ("all", "extension", "universe"):
            with self.assertRaises(ValueError):
                run("edit_days", params, T0, "alpha", scope)
        with self.assertRaises(ValueError):
            run("rank_then_check", {}, T0, "beta")
        with self.assertRaises(ValueError):
            run("edit_days", dict(params, stop="2025-02-01"), T0, "alpha")
        with self.assertRaises(ValueError):
            run("edit_days", params, "2025-03-01T00:00:00Z", "alpha")
        with patch.object(self.engine.reference, "answers", return_value=[]):
            bad = run("edit_days", params, T0, "beta")
        self.assertEqual((bad["status"], bad["verified"]), ("unknown", False))


if __name__ == "__main__":
    unittest.main()
