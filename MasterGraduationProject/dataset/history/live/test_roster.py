"""Run from dataset/history with python -B -m unittest live.test_roster."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from business.reference import independent
from expanded.wiki_audit import T0, T1, example
from live.roster import Backend, DEFAULT_ROOT, ENTRIES, HISTORY, WIKI, _roots, duckdb, profile


def digest(value):
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


class PrefixRoots(unittest.TestCase):
    def test_timestamp_ties_and_explicit_zero(self):
        # The original corpus can have no matches. Test a positive example
        # with tied timestamps, unknown parents and half-open time bounds.
        titles = {1: "Apple", 2: "A", 3: "apple", 4: "BA"}
        start = datetime(2025, 1, 17)
        stop = datetime(2025, 1, 31)
        edits = [(2, 1, start, 0), (1, 5, start, 0), (1, 3, start, 0),
                 (3, 4, start, 0), (4, 6, start, 0), (1, 7, start, None),
                 (1, 8, start, 5), (1, 9, stop, 0), (2, 10, start-timedelta(seconds=1), 0)]
        expected = [(1, 3, start.isoformat()), (1, 5, start.isoformat()), (2, 1, start.isoformat())]
        params = {"start": "2025-01-17", "stop": "2025-01-31", "prefix": "A"}
        sql = (HISTORY / "business" / ENTRIES["prefix_roots"]["sql_file"]).read_text("utf8")
        with duckdb.connect(":memory:") as db:
            db.execute("CREATE TABLE pages(page_id BIGINT,title VARCHAR)")
            db.execute("CREATE TABLE edits(page_id BIGINT,rev BIGINT,ts TIMESTAMP,parent BIGINT)")
            db.executemany("INSERT INTO pages VALUES (?,?)", list(titles.items()))
            db.executemany("INSERT INTO edits VALUES (?,?,?,?)", edits)
            self.assertEqual(db.execute(sql, params).fetchall(), expected)
        self.assertEqual(_roots(edits, titles, start.date(), stop.date(), "A"), expected)
        data = dict(pages=[(i, title, 1, 10) for i, title in titles.items()],
                    edits=edits, sources=(), tokens=(), traffic=())
        old = independent(data, dict(params, split="2025-01-24", k=10, min_edits=1,
                                     min_bytes=10, min_days=2, min_members=2))
        self.assertEqual(old["prefix_roots"], expected)


@unittest.skipUnless((DEFAULT_ROOT / "objects_manifest.json").is_file(), "Extension data unavailable")
class Extension(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = Backend()
        cls.addClassCleanup(cls.backend.close)

    def test_all_daily_signatures(self):
        self.assertEqual(set(ENTRIES), {t for t in WIKI if profile(t) == "daily"})
        self.assertEqual(len(ENTRIES), 20)
        scope = digest(sorted(self.backend.roster))
        self.assertEqual(scope, "96b0819cc4edf5c74f6046ee99305c80881adaa5a4cd4db576db5b9d7bf1e023")
        for name, entry in ENTRIES.items():
            for variant, at in enumerate((T0, T1)):
                with self.subTest(tool=name, when=at):
                    p = example(name, variant)
                    out = self.backend.execute(name, p, at, ("alpha", "beta")[variant])
                    self.assertTrue(out["verified"])
                    self.assertEqual(out["status"], "ok" if out["rows"] else "empty")
                    self.assertEqual(out["sql_calls"], 1)
                    self.assertEqual(out["sql_sha256"], entry["sql_sha256"])
                    self.assertEqual(out["columns"], [col["sql_name"] for col in entry["outputs"]])
                    self.assertEqual(out["reference_sha256"], digest(out["rows"]))
                    self.assertEqual(out["scope_sha256"], scope)
                    self.assertEqual(out["scope_size"], 50000)
                    self.assertEqual(out["scope"], "extension")
                    self.assertEqual(out["snapshot"], "wiki-extension-v1/" + at[:10])
                    stop = date.fromisoformat(at[:10]) - timedelta(days=1)
                    self.assertEqual(out["bindings"]["stop"], str(stop))
                    self.assertEqual(out["bindings"]["start"], str(stop - timedelta(days=2*p["width_days"])))
                    self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
                    if name == "prefix_roots":
                        self.assertEqual(len(out["rows"]), (7, 0)[variant])

    def test_arrival_and_visibility(self):
        run = self.backend.execute
        p = {"width_days": 7}
        late = run("edit_days", p, T1, "alpha")
        self.assertEqual(late["rows"][-1][0], "2025-02-26")
        last = self.backend.db.execute("SELECT max(ts)::DATE FROM raw_edits").fetchone()[0]
        self.assertEqual(last, date(2025, 2, 28))
        first = run("edit_days", p, "2025-02-01T08:00:00+08:00", "beta")
        self.assertEqual(first["as_of"], T0)
        self.assertEqual(first["rows"][-1][0], "2025-01-30")
        self.assertEqual(first["rows"], run("edit_days", p, T0, "alpha")["rows"])
        self.assertEqual(self.backend.db.execute("SELECT max(day_utc) FROM traffic").fetchone()[0],
                         date(2025, 1, 30))
        self.assertLess(self.backend.db.execute("SELECT max(ts) FROM edits").fetchone()[0],
                        datetime(2025, 2, 1))

    def test_policy_and_contract(self):
        run = self.backend.execute
        p = {"width_days": 7}
        denied = run("edit_days", p, T0, "gamma")
        self.assertEqual((denied["status"], denied["verified"], denied["sql_calls"], denied["rows"]),
                         ("denied", True, 0, []))
        for args in [("edit_days", p, T0, "alpha", "all"), ("rank_then_check", {}, T0, "alpha"),
                     ("edit_days", dict(p, start="2025-01-16"), T0, "alpha"),
                     ("edit_days", {"width_days": True}, T0, "alpha"),
                     ("growth_top", dict(p, k=True), T0, "alpha"),
                     ("edit_days", p, "2025-03-01T00:00:00Z", "alpha"),
                     ("edit_days", p, "2025-02-01T00:00:00", "alpha")]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                run(*args)

    def test_reference_disagreement(self):
        with patch.object(self.backend.reference, "answers", return_value=[]):
            bad = self.backend.execute("edit_days", {"width_days": 3}, T0, "alpha")
        self.assertFalse(bad["verified"])
        self.assertEqual(bad["status"], "unknown")
        self.assertEqual(bad["error"], "independent_ordered_result_mismatch")


if __name__ == "__main__":
    unittest.main()
