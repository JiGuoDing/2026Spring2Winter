"""Boundary cases for the two ranking queries, with no database access."""
from copy import deepcopy
from unittest import TestCase

from track.overlap import PINS, count, describe, fingerprint


RULES = [(tenant, scope, "2025-02-01", "2025-03-01")
         for scope in ("wiki", "filings") for tenant in ("alpha", "beta")]


def pair(label, at, *, source=None, user="alice", tenant="alpha", filing=False):
    tool = "filings/working_capital" if filing else "growth_top"
    params = dict(k=2, report_day="2023-12-31") if filing else dict(k=2, width_days=3)
    request = dict(id=label, tenant=tenant, user=user, object="all",
                   scope="filings" if filing else "wiki", intent="review" if source else "base",
                   params=params, steps=[tool], at=at, action="scheduled_review" if source else "independent")
    rows = [[2], [1]]
    step = dict(tool=tool, verified=True, status="ok", rows=rows, columns=["id"],
                reference_sha256=fingerprint(rows), sql_calls=1)
    if filing:
        step.update(sql_sha256=PINS["business/filings/working_capital.sql"],
                    bindings=dict(clock=at, tenant=tenant, **params), portfolio="all",
                    snapshot="filings-v2/" + at[:10] + "/hash", portfolio_sha256="members",
                    scope_bindings={}, scoped_sql_sha256="applied", pending_corrections=0,
                    visible_reports=2, portfolio_size=2)
    else:
        step.update(sql_sha256=PINS["business/growth_top.sql"], origin_tenant=tenant,
                    as_of="2025-02-02T00:00:00Z", snapshot="daily/all/2025-02-02",
                    input_snapshot="versions-0" if source else "versions-1",
                    scope="all", scope_sha256="members", scope_size=2,
                    bindings=dict(start="2025-01-26", split="2025-01-29", stop="2025-02-01", k=2))
    if source:
        request["case_source"] = source
    return request, dict(steps=[step], derived=dict(case_source=source))


class Overlap(TestCase):
    def setUp(self):
        self.base = pair("a", "2025-02-02T12:00:00Z")
        self.review = pair("z", "2025-02-03T08:00:00Z", source="a")

    def test_distinguish_day_from_revision_and_exclude_original(self):
        stats = count([self.base, self.review], RULES)["wiki"]
        self.assertEqual(stats["literal"]["either"], 0)
        self.assertEqual(stats["tool_snapshot"]["source"], 1)
        self.assertEqual(stats["tool_snapshot"]["other"], 0)

    def test_multiple_matches_still_one_review(self):
        earlier = [pair(label, "2025-02-02T13:00:00Z", user=label) for label in ("b", "c")]
        result = count([self.base, *earlier, self.review], RULES)["wiki"]["tool_snapshot"]
        self.assertEqual((result["other_user_nonreview"], result["both"], result["either"]), (1, 1, 1))

    def test_tenant_or_roster_difference(self):
        beta = pair("b", "2025-02-02T13:00:00Z", tenant="beta")
        changed = pair("c", "2025-02-02T15:00:00Z")
        changed[1]["steps"][0]["scope_sha256"] = "new"
        result = count([self.base, beta, changed, self.review], RULES)["wiki"]
        self.assertEqual(result["same_snapshot"]["other"], 0)

    def test_filing_snapshot_clock_and_simultaneous_arrival(self):
        options = dict(filing=True)
        source = pair("a", "2025-02-02T13:00:00Z", **options)
        before = pair("b", "2025-02-03T07:00:00Z", **options)
        same = pair("c", "2025-02-03T08:00:00Z", **options)
        review = pair("z", "2025-02-03T08:00:00Z", source="a", **options)
        stats = count([source, before, same, review], RULES)["filings"]
        self.assertEqual(stats["same_snapshot"]["source"], 0)
        self.assertEqual(stats["same_snapshot"]["other"], 1)
        self.assertEqual(stats["tool_snapshot"]["other"], 0)
        self.assertEqual(count([source, same, review], RULES)["filings"]["same_snapshot"]["other"], 0)

    def test_equal_input_with_changed_order_is_not_equal_result(self):
        change = pair("other", "2025-02-02T13:00:00Z")
        s = change[1]["steps"][0]
        s["rows"].reverse()
        s["reference_sha256"] = fingerprint(s["rows"])
        result = count([self.base, change, self.review], RULES)["wiki"]["tool_snapshot"]
        self.assertEqual((result["other"], result["other_input_with_different_result"]), (0, 1))

    def test_reject_wrong_clock_and_no_permission(self):
        r, t = deepcopy(self.base)
        s = t["steps"][0]
        with self.assertRaises(ValueError):
            describe(r, s, [])
        s["bindings"]["stop"] = "2025-02-03"
        with self.assertRaises(ValueError):
            describe(r, s, RULES)
