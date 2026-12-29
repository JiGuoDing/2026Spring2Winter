from copy import deepcopy
from datetime import date, datetime
from unittest import TestCase
from unittest.mock import patch

from continuation import workflows as w
from track import reference as ref


class TrackingReference(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daily = (w.wiki.TOOL, "bot", {"width_days": 3, "k": 20}, "2025-02-02T08:10:14Z", "beta")
        cls.annual = (w.finance.TOOL, "all", {"report_day": "2023-12-31", "k": 5}, "2025-02-27T18:00:01Z", "gamma")
        cls.first = w.execute(*cls.daily)
        cls.second = w.execute(*cls.annual)

    def test_both_live_queries(self):
        self.assertTrue(ref.verify(*self.daily, self.first))
        self.assertTrue(ref.verify(*self.annual, self.second))

    def test_empty_annual_ranking(self):
        args = (w.finance.TOOL, "off_cycle", self.annual[2], "2025-02-20T11:00:01Z", "beta")
        result = w.execute(*args)
        self.assertTrue(ref.verify(*args, result))
        self.assertEqual(result["sql_calls"], 1)
        with self.assertRaises(ValueError):
            ref.verify(*args, dict(result, sql_calls=2))

    def test_invalid_step_clock(self):
        for args, record in ((self.daily, self.first), (self.annual, self.second)):
            with self.assertRaises(ValueError):
                ref.verify(*args, dict(record, step_snapshots=[record["snapshot"]]))

    def test_source_order_and_value(self):
        for args, record in ((self.daily, self.first), (self.annual, self.second)):
            bad = deepcopy(record)
            bad["first"].reverse()
            with self.assertRaises(ValueError):
                ref.verify(*args, bad)
            bad = deepcopy(record)
            bad["second"][0][0] = True
            with self.assertRaises(ValueError):
                ref.verify(*args, bad)
            bad["second"][0][0] = 1
            bad["second"][0][2] = None
            with self.assertRaises(ValueError):
                ref.verify(*args, bad)

    def test_policy_and_time(self):
        for args, record, who in ((self.daily, self.first, "gamma"), (self.annual, self.second, "beta")):
            with self.assertRaises(ValueError):
                ref.verify(*args[:-1], who, record)
        with self.assertRaises(ValueError):
            ref.verify(*self.daily[:3], "2025-02-01T08:10:14Z", self.daily[-1], self.first)
        with self.assertRaises(ValueError):
            ref.verify(*self.annual[:3], "2025-03-01T00:00:00Z", self.annual[-1], self.second)

    def test_crossing_day_missing_and_new_entrant(self):
        # Seven days span Jan 26–Feb 1. The last day is first readable Feb 3.
        obs = {1: [3, 1, 0, 4, 1, 1, 0], 2: [2, 1, 0, 3, 1, 1, -1],
               3: [3, 1, 0, 4, 1, 0, 50]}
        views = {pid: [-1]*9+series+[-1]*25 for pid, series in obs.items()}
        ref._board.cache_clear()
        self.addCleanup(ref._board.cache_clear)
        with patch.object(ref.facts, "_page_scope", return_value=([1, 2, 3], None)), \
             patch.object(ref.facts, "_wiki_facts", return_value=(views, {})):
            first, second, _ = ref._pages("bot", {"width_days": 3, "k": 2}, datetime(2025, 2, 3), "beta")
        self.assertEqual([x[0] for x in first], [1, 2])
        self.assertEqual(second[0], [1, 1, 2, 3, 4, 0, -5, -3, 2, 2, 1, -3, "retained"])
        self.assertEqual(second[1], [2, 2, 2, 2, 3, None, None, None, None, 2, 1, -3, "missing_new_day"])

    def test_correction_future_unreported_and_missing_fact(self):
        now = datetime(2025, 2, 15)
        docs = []
        known = {}
        names = ("us-gaap:AssetsCurrent", "us-gaap:LiabilitiesCurrent")
        for i, cik in enumerate(("X", "Y", "Z")):
            for year in (2023, 2024):
                acc = cik + str(year)
                release = now + ref.DAY if acc == "Z2024" else now
                docs.append((acc, cik, "", date(year, 12, 31), release))
                known[acc, names[0]] = 3-i
                if acc != "Y2024":
                    known[acc, names[1]] = 0
        facts = (docs, {"X2024": [now], "Z2023": [now+ref.DAY]}, {}, known)
        with patch.object(ref.facts, "_financial_facts", return_value=facts):
            first, second, clocks = ref._filings("all", {"report_day": "2023-12-31", "k": 5}, now)
        self.assertEqual(len(first), 3)
        self.assertEqual([row[-1] for row in second], ["pending_correction", "missing_balance", "no_visible_filing"])
        self.assertIsNone(second[-1][3])
        self.assertEqual(clocks[0], clocks[1])
