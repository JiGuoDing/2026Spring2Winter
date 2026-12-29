"""Checks for metadata-only cross-validation of the fixed January gap."""
import unittest
from missing_directive29 import START, movement, delete_support, overlap, group


class TestHistoricalSignals(unittest.TestCase):
    def setUp(self):
        self.target = dict(page_id=2, rev=7, title="A", ts="2025-01-28 00:00:00", expected_digest="recorded")
        self.first = dict(page_id=2, rev=7, title="A", ts=self.target['ts'],
                          parent=0, entity="revision", action="create", ns=0)
        self.pre = dict(page_id=2, rev=7, root_or_first_child=7, root_move_logs=[4])
        self.log = dict(kind="move", src="A", dst="B", op="move", no_redirect=0,
                        at_utc=self.first['ts'], log_id=4, associated=3)
        self.deleted = dict(page_id=2, title="A", ns=0, entity="page", action="delete",
                            ts="2025-02-02 00:00:00")
        self.record = dict(ts=self.deleted["ts"], src="A", kind="delete", op="delete_redir", log_id=6)
        self.post = dict(page_id=2, rev=7, delete_steps=[dict(event=self.deleted, matched=[self.record])])

    def test_movement_does_not_assume_associated_revision_is_the_redirect(self):
        m = movement(self.pre, self.target, self.first, self.log)
        self.assertTrue(m["root_is_head"])
        self.assertTrue(m["association_present"])
        self.assertFalse(m["associated_with_head"])
        self.assertFalse(m["associated_with_root"])

    def test_later_edit_is_distinct(self):
        m = movement(dict(self.pre, rev=11), dict(self.target, rev=11), self.first, self.log)
        self.assertFalse(m["root_is_head"])

    def test_unpaired_movement_invalid(self):
        for wrong in (dict(src=""), dict(dst=None), dict(dst="A"), dict(src="C"), dict(no_redirect=1),
                      dict(log_id=2), dict(at_utc=START), dict(op="delete")):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                movement(self.pre, self.target, self.first, dict(self.log, **wrong))

    def test_delete_requires_matching_event_and_log(self):
        self.assertEqual(delete_support(self.target, self.post, [self.deleted], [self.record]), 6)
        self.assertIsNone(delete_support(self.target, self.post, [], [self.record]))
        self.assertIsNone(delete_support(self.target, self.post, [self.deleted], []))
        self.assertIsNone(delete_support(self.target, self.post, [self.deleted], [self.record, self.record]))
        self.assertIsNone(delete_support(dict(self.target, title="B"), self.post, [self.deleted], [self.record]))
        with self.assertRaises(ValueError):
            delete_support(dict(self.target, rev=3), self.post, [self.deleted], [self.record])

    def test_generic_delete_does_not_describe_role(self):
        generic = dict(self.record, op="delete")
        self.post["delete_steps"][0]["matched"] = [generic]
        self.assertIsNone(delete_support(self.target, self.post, [self.deleted], [generic]))

    def test_intervening_actions_fail_closed(self):
        for page, parent in [(2, 8), (8, 7)]:
            extra = dict(self.first, ts=START, page_id=page, parent=parent, rev=9)
            self.assertIsNone(delete_support(self.target, self.post, [extra, self.deleted], [self.record]))

    def test_lookup_keeps_owner_revision_and_checksum_distinct(self):
        counts, hits = overlap({2: self.target}, {"local": [(3, 8, "recorded"), (2, 7, "different"),
                                                         (2, 7, ""), (3, 9, "different")]})
        self.assertEqual(counts, {"local": 3})
        self.assertEqual(hits[2], [dict(source="local", owner=False, revision=False, checksum=True),
                                   dict(source="local", owner=True, revision=True, checksum=False)])

    def test_invalid_or_late_targets_rejected(self):
        for change in (dict(expected_digest=""), dict(page_id=8), dict(ts=START)):
            with self.assertRaises(ValueError):
                overlap({2: dict(self.target, **change)}, {})

    def test_union_does_not_double_count(self):
        rows = [dict(same_revision_redirect=role, delete_log_id=log, candidates=[], movement=None,
                     same_revision_ordinary=False) for role, log in [(True, 5), (True, None), (False, 6)]]
        counts = group(rows)
        self.assertEqual((counts["same_role_recorded"], counts["corroborated_redirect_deletion"],
                          counts["both_later_signals"], counts["either_later_signal"]), (2, 2, 1, 3))


if __name__ == "__main__":
    unittest.main()
