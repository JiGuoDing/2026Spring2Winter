"""Small controls for the stopping rule, branch bound and identity-preserving merge."""
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch

from grow29 import cohorts, publish


class WholeCohort(TestCase):
    def test_conservative_bound(self):
        rows = [dict(action="independent", intent=k)
                for k in (*cohorts.policy.PAGES, *cohorts.policy.COMPANIES, "growth_top")]
        self.assertEqual(cohorts.bound(rows + [dict(row, action="resend") for row in rows]), 4)

    def setUp(self):
        self.start = dict(wave=22, users=1500, requests=99995)
        self.plan = dict(wave=23, users=60, regular=8, max_follow_ups=2, low=100003, high=100005)
        self.done = dict(wave=23, users=60, count=8, reviews=1)

    def test_stop_without_truncation(self):
        levels = [self.start]
        publish.step(levels, self.plan, self.done)
        self.assertEqual(levels[-1], dict(wave=23, users=1560, requests=100004, regular=8, reviews=1))
        with self.assertRaises(ValueError):
            publish.step(levels, dict(self.plan, wave=24), dict(self.done, wave=24))

    def test_reject_skipped_users_and_wrong_counts(self):
        for adjustment in ({"wave":24}, {"count":5}, {"users":59}, {"reviews":3}, {"reviews":-1}):
            with self.assertRaises(ValueError):
                publish.step([self.start], self.plan, self.done | adjustment)

    def test_byte_preservation_and_attribution(self):
        for flags, host, expected in (({}, "gpu04", "inherited"), ({}, "local", "new_users"),
                                      ({"case_source":"old"}, "local", "tracking")):
            raw = (b'{"id": "x", "at":"t"}\n',
                   publish.build.encode(dict(id="x", **flags)),
                   publish.build.encode(dict(id="x", at="t", steps=[dict(host=host)])))
            with patch.object(publish.gzip, "open", side_effect=[BytesIO(line) for line in raw]):
                [(pos, (_, _, unchanged, origin))] = list(publish.unchanged())
                self.assertEqual((pos, unchanged, origin), (("t", "x"), raw, expected))

    def test_duplicate_between_old_and_new(self):
        # The archive rejects a repeated request ID before writing any file.
        row = dict(at="2025-02-01T00:00:00Z", id="r", user="u", scope="wiki", action="independent",
                   intent="test", language="en")
        t = dict(at=row["at"], id="r", steps=[dict(status="denied", verified=True, sql_calls=0, rows=[])],
                 status="denied")
        item = ((row["at"], "r"), (row, t, (b"x\n", b"y\n", b"z\n"), "inherited"))
        with self.assertRaisesRegex(ValueError, "duplicate ID"):
            publish.release.archive_stream(None, [[item], [item]], False)
