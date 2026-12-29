"""Negative cases for revision, ownership, time, and role checks."""
import unittest

from role_bridge30 import (
    FOOTER, WINDOW, changed_revision, classify, february, move_at_birth,
    trace_chain, unique, verify_move, verify_route,
)


class TestRoleBridge(unittest.TestCase):
    def setUp(self):
        self.head = dict(page_id=1, rev=12, title="A", parent=11, nbytes=36,
                         ts="2025-01-29 12:00:00", expected_digest="x")
        self.page = dict(page_id=1, rev=12, title="A", nbytes=36,
                         ns=0, is_redirect=False, is_wikitext=True)
        self.event = dict(page_id=1, rev=12, title="A", parent=11, nbytes=36, ns=0,
                          ts=self.head["ts"], entity="revision", action="create", source_row=100,
                          content_hash="x")
        self.first = dict(self.event, ts="2025-01-28 12:00:00", rev=11, parent=0, source_row=99)
        self.later = dict(self.event, rev=13, parent=12, ts=FOOTER, source_row=150)
        self.move = dict(log_id=90, kind="move", op="move", at_utc=self.first["ts"],
                         src="A", dst="B", no_redirect=0, associated=33)
        self.action = dict(page_id=3, entity="page", action="move", rev=None, ns=0,
                           ts=self.move["at_utc"], title="B", source_row=56)
        self.assoc = dict(self.first, page_id=3, title="B", rev=33, source_row=57)

    def test_missing_ordinary_row_is_not_an_ordinary_label(self):
        self.assertIsNone(february(self.head, [], [])["later_role_evidence"])
        self.assertEqual(february(self.head, [self.page], [])["later_role_evidence"], "ordinary")
        redir = dict(self.page, is_redirect=True)
        self.assertEqual(february(self.head, [redir], [])["later_role_evidence"], "redirect")

    def test_ambiguous_reverse_lookups(self):
        for alt in (dict(self.page, page_id=7, title="C"),
                    dict(self.page, page_id=8, rev=9),
                    dict(self.page, rev=14, title="B")):
            with self.subTest(alt=alt):
                self.assertIsNone(february(self.head, [self.page, alt], [])["later_role_evidence"])

    def test_incomplete_or_different_metadata(self):
        for change in [dict(ns=118), dict(title="B"), dict(rev=11), dict(nbytes=33),
                       dict(is_redirect=None), dict(is_wikitext=False), dict(is_wikitext=None)]:
            with self.subTest(change=change):
                self.assertIsNone(february(self.head, [dict(self.page, **change)], [])["later_role_evidence"])

    def test_whole_month_repeated_revision_held_even_outside_footer(self):
        reused = dict(self.later, page_id=4, title="B", rev=12, ts="2025-02-14 09:00:00")
        result = february(self.head, [self.page], [reused])
        self.assertIsNone(result["later_role_evidence"])
        self.assertIn("revision_reappears_in_february_events", result["barriers"])

    def test_foreign_child_and_title_at_both_bounds(self):
        for e in (dict(self.later, page_id=7, title="C"),
                  dict(self.later, page_id=3, parent=0, ts=WINDOW[1])):
            self.assertIsNone(february(self.head, [self.page], [e])["later_role_evidence"])
        after = dict(self.later, ts="2025-02-01 09:31:22")
        result = february(self.head, [self.page], [after])
        self.assertEqual(result["later_role_evidence"], "ordinary")
        self.assertEqual(result["direct_successors"], [150])

    def test_later_matching_hash_is_not_a_version_match(self):
        page = dict(self.page, rev=13, is_redirect=True)
        metadata = february(self.head, [page], [self.later])
        later = changed_revision(self.head, page, [self.later])
        self.assertTrue(later["matching_metadata_and_hash"])
        self.assertFalse(later["counts_as_same_revision"])
        r = classify(dict(root_created_field="matches_root", identity_support=True), metadata, later,
                     dict(delete_log_id=72))
        self.assertIsNone(r["role"])
        self.assertIn("later_deletion_hint_only", r["barriers_or_cautions"])
        self.assertIn("same_digest_different_revision", r["barriers_or_cautions"])
        self.assertFalse(r["approved_for_sampling"])

    def test_nonmatching_hash_or_owner(self):
        page = dict(self.page, rev=13)
        result = changed_revision(self.head, page, [dict(self.later, content_hash="other")])
        self.assertFalse(result["matching_metadata_and_hash"])
        with self.assertRaises(ValueError):
            changed_revision(self.head, page, [dict(self.later, page_id=5)])

    def test_same_version_cannot_substitute_for_identity(self):
        metadata = february(self.head, [self.page], [])
        result = classify(dict(root_created_field="matches_root", identity_support=False, birth="competing_draft"),
                          metadata, None, dict(delete_log_id=None))
        self.assertIsNone(result["role"])
        self.assertEqual(result["status"], "identity_unsettled")

    def test_explicit_creation_with_missing_created_field(self):
        metadata = february(self.head, [self.page], [])
        result = classify(dict(root_created_field="missing", identity_support=True),
                          metadata, None, dict(delete_log_id=None))
        self.assertEqual(result["role"], "ordinary")
        self.assertIn("created_field_missing", result["barriers_or_cautions"])
        self.assertFalse(result["body_verified"])
        self.assertFalse(result["eligible_for_body_tasks"])

    def test_chain_back_to_root_or_prior_revision(self):
        events = [self.event, self.first]
        self.assertEqual(trace_chain(self.head, 0, events), [self.first, self.event])
        self.assertEqual(trace_chain(self.head, 11, events), [self.event])
        self.assertEqual(trace_chain(self.head, 11, [self.event]), [self.event])

    def test_foreign_owner_fork_late_edit_gap_or_clock_reversal(self):
        for edits in [[self.first, dict(self.first, page_id=9)],
                      [self.first, dict(self.event, rev=20, page_id=9)],
                      [self.first, dict(self.event, rev=18, parent=0)],
                      [dict(self.first, ts=WINDOW[1])],
                      [dict(self.first, ts="2025-01-30 09:00:00")],
                      [dict(self.first, parent=12)], []]:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                trace_chain(self.head, 0, [self.event, *edits])

    def test_anchor_child_ambiguity(self):
        with self.assertRaises(ValueError):
            trace_chain(self.head, 11, [self.event, dict(self.event, page_id=4, rev=55)])

    def test_move_association_belongs_to_distinct_page(self):
        pair = [self.action, self.assoc]
        old = dict(self.page, page_id=3, rev=15)
        self.assertTrue(move_at_birth(self.first, [self.move], pair, [old])["older_owner_in_roster"])
        for rows in ([dict(old, page_id=29)], [old, old]):
            with self.assertRaises(ValueError):
                move_at_birth(self.first, [self.move], pair, rows)
        with self.assertRaises(ValueError):
            move_at_birth(dict(self.first, page_id=3), [self.move], pair, [])
        with self.assertRaises(ValueError):
            move_at_birth(self.first, [dict(self.move, no_redirect=1)], pair, [])

    def test_move_association_time_and_name_pair(self):
        older = dict(self.assoc, title="A", ts="2025-01-28 11:59:59")
        self.assertEqual(verify_move(self.move, self.action, older)["lag_seconds"], 1)
        for wrong in [dict(older, title="B"), dict(self.assoc, title="A"), dict(older, page_id=1),
                      dict(self.assoc, ts="2025-01-28 12:00:02")]:
            with self.assertRaises(ValueError):
                verify_move(self.move, self.action, wrong)

    def test_no_silent_name_change(self):
        with self.assertRaises(ValueError):
            verify_route(self.head, [], [dict(self.first, title="C"), self.event], [])
        with self.assertRaises(ValueError):
            unique([self.event, self.event], "source_row")


if __name__ == "__main__":
    unittest.main()
