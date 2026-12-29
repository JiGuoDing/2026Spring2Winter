"""Bounded checks. No workload generation, remote contact or file changes."""
from collections import Counter
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from grow29 import audit as a


class Shape(TestCase):
    def setUp(self):
        self.public = {k: k for k in a.build.PUBLIC}
        self.binding = {"id": "id", "intent": "query"}
        self.trace = {"id": "id", "at": "at", "steps": []}

    def _raw(self):
        return tuple(map(a.build.encode, (self.public, self.binding, self.trace)))

    def test_join_and_isolation(self):
        self.assertEqual(a._decode(self._raw()), (self.public | self.binding, self.trace))
        self.binding["at"] = "later"
        with self.assertRaises(ValueError):
            a._decode(self._raw())

    def test_key_time_line(self):
        raw = self._raw()
        with self.assertRaises(ValueError):
            a._decode((raw[0], raw[1], raw[2][:-1]))
        for field in ("id", "at"):
            other = dict(self.trace, **{field: "changed"})
            with self.assertRaises(ValueError):
                a._decode((raw[0], raw[1], a.build.encode(other)))

    def test_truncated_trace(self):
        original = self._raw()
        with patch.object(a.gzip, "open", side_effect=[BytesIO(x) for x in (*original[:2], b"")]), ExitStack() as pool:
            with self.assertRaises(ValueError):
                list(a._triples(pool, Path(".")))

    def test_changed_summary(self):
        a._pins(a.BASE, {"summary.json": a.PIN})
        with self.assertRaises(ValueError):
            a._pins(a.BASE, {"summary.json": "0"*64})

    def test_cases(self):
        row = dict(source="q", scope="wiki", state="open_at_stop")
        with patch.object(a.gzip, "open", return_value=BytesIO(a.build.encode(row))):
            self.assertEqual(a._check_cases(Path("."), [row]), {"wiki":{"open_at_stop":1}})
        for expected in ([], [dict(row, state="requested")], [row, row]):
            with patch.object(a.gzip, "open", return_value=BytesIO(a.build.encode(row))):
                with self.assertRaises(ValueError):
                    a._check_cases(Path("."), expected)

    def test_one_follow_up(self):
        row = dict(case_source="m", action="scheduled_review", parent=None)
        trace = dict(steps=["x"])
        prior = {"m": {"snapshot":"daily"}}
        with patch.object(a.build, "checked", return_value=trace):
            a._review(row, trace, prior)
            self.assertFalse(prior)
            with self.assertRaises(ValueError):
                a._review(row, trace, prior)

    def test_first_crossing(self):
        levels = [dict(wave=12, users=900, requests=58630),
                  dict(wave=13, users=960, requests=99999, regular=41000, reviews=369),
                  dict(wave=14, users=1020, requests=100009, regular=7, reviews=3)]
        regular = Counter({13:41000, 14:7})
        reviews = Counter({13:369, 14:3})
        self.assertEqual(a._check_levels(levels, [13,14], regular, reviews), (100009, 1020))
        with self.assertRaises(ValueError):
            a._check_levels(levels[:2], [13], regular, reviews)
        with self.assertRaises(ValueError):
            a._check_levels(levels + [dict(wave=15, users=1080, requests=100009, regular=0, reviews=0)],
                            [13,14,15], regular, reviews)
        with self.assertRaises(ValueError):
            a._check_levels(levels, [13,14], regular, Counter({13:370,14:2}))
