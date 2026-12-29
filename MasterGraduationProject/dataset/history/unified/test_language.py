"""Exhaust the closed bilingual question space, including near-neighbor meanings."""
from itertools import product
import json
from pathlib import Path
import re
import unittest

from unified.language import DEFAULTS, parse, render


class Language(unittest.TestCase):
    def test_all_slots_and_wordings(self):
        # Defined independently of the reverse lookup to catch omissions.
        catalog = Path(__file__).resolve().parents[1] / "business/catalog/catalog.json"
        topics = {k for k, row in json.loads(catalog.read_bytes())["entries"].items()
                  if row["time_profile"] in {"revision", "filings"}}
        self.assertEqual(len(topics), 13)
        topics.update(("screen_comparison", "filings/asset_brief"))
        unique = set()
        for intent in topics:
            params = [{}]
            if intent in ("growth_top", "rank_then_check", "check_then_rank", "screen_comparison"):
                params = [dict(width_days=w, k=k) for w, k in product([3, 7], [10, 20])]
                if intent != "growth_top":
                    params = [dict(p, min_edits=m) for p in params for m in [1, 3]]
            if intent == "ref_distribution":
                params = [dict(threshold=t) for t in [5, 10]]
            if intent == "long_uncited":
                params = [dict(k=k, min_bytes=b) for k, b in product([10, 20], [2048, 4096])]
            if intent in ("filings/working_capital", "filings/ranked_evidence"):
                params = [dict(k=k, report_day=d) for k, d in product([5, 10], ["2023-12-31", "2024-12-31"])]
            if intent == "filings/publication_batches":
                params = [dict(days=d) for d in [1, 7]]
            follow = [False, True] if intent in ("rank_then_check", "filings/ranked_evidence") else [False]
            for p, lang, variant, f in product(params, ("zh", "en"), [0, 1], follow):
                text = render(intent, p, lang, variant, follow=f)
                self.assertNotIn(text, unique)
                unique.add(text)
                self.assertEqual(parse(text, lang), (intent, p))
                literals = set(re.findall(r"[0-9]{4}-[0-9]{2}-[0-9]{2}|[0-9]+", text))
                self.assertEqual(literals, {str(x) for x in p.values()})
        self.assertEqual(len(unique), 248)
        self.assertEqual(set(DEFAULTS), {"zh", "en"})

    def test_same_slots_opposite_screening_order(self):
        p = dict(width_days=7, k=10, min_edits=3)
        cases = {
            "按两期各 7 天的访问增量先取前 10 页。逐页标出后期修订至少 3 次且当前显式引注为零的情况，保留整榜。": "rank_then_check",
            "比较两期各 7 天的访问量。先筛出后期修订至少 3 次且当前显式引注为零的页面，再按访问增量取前 10 页。": "check_then_rank",
        }
        for sample, intent in cases.items():
            self.assertEqual(parse(sample, "zh"), (intent, p))
            with self.assertRaises(ValueError):
                parse(sample, "en")
            with self.assertRaises(ValueError):
                parse(sample.replace("至少", "少于"), "zh")

    def test_reject_unbound_or_noncanonical_slots(self):
        for bad in [{"days": True}, {"days": "1"}, {"days": 7.0}, {"days": 1, "tenant": "alpha"}, {}]:
            with self.assertRaises(ValueError):
                render("filings/publication_batches", bad, "zh", 0)
        with self.assertRaises(ValueError):
            render("filings/latest_report", {}, "en", 1, follow=True)
        with self.assertRaises(ValueError):
            render("filings/working_capital", {"k": 5, "report_day": "2024-02-30"}, "en", 1)


if __name__ == "__main__":
    unittest.main()
