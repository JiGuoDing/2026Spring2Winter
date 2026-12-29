"""Check the incremental vocabulary independently of the reverse dictionary."""
from itertools import product
import unittest

from chain import language as chain
from live import language as live
from scale.language import BRANCHES, parse, render


class ScaleQuestions(unittest.TestCase):
    def test_exact_new_routes(self):
        self.assertTrue(BRANCHES.keys().isdisjoint(chain.BRANCHES))
        self.assertEqual(len(BRANCHES), 4)
        self.assertEqual(set(map(tuple, BRANCHES.values())), {
            ("growth_top", "wiki_streak"),
            ("growth_top", "wiki_edit_overlap"),
            ("filings/working_capital", "filings/liquidity_for_reports"),
            ("filings/working_capital", "filings/capital_change_for_reports"),
        })

    def test_bilingual_round_trip(self):
        seen = set()
        for intent, (source, tool) in BRANCHES.items():
            if source == "growth_top":
                cases = [dict(k=k, width_days=w) for k, w in product((10, 20), (3, 7))]
            else:
                cases = [dict(k=k, report_day=d) for k, d in product((5, 10), ("2023-12-31", "2024-12-31"))]
            for params, lang, variant in product(cases, ("zh", "en"), (0, 1)):
                text = render(intent, params, lang, variant)
                self.assertNotIn(text, seen)
                seen.add(text)
                for value in params.values():
                    self.assertIn(str(value), text)
                self.assertNotIn(tool, text)
                self.assertIn("原榜" if lang == "zh" else "order", text)
                self.assertEqual(parse(text, lang), (intent, params))
                parse(text, lang)[1].clear()
                self.assertEqual(parse(text, lang), (intent, params))
                for earlier in (chain, live):
                    with self.assertRaises(ValueError):
                        earlier.parse(text, lang)
                with self.assertRaises(ValueError):
                    parse(text, "zh" if lang == "en" else "en")
        self.assertEqual(len(seen), 64)

    def test_reject_result_ids_and_clock(self):
        for intent, (source, _) in BRANCHES.items():
            p = dict(width_days=3, k=10) if source == "growth_top" else dict(report_day="2023-12-31", k=5)
            for bad in ({}, dict(p, k=True), dict(p, k=float(p["k"])), dict(p, page_ids=[123]),
                        dict(p, reports=[]), dict(p, tenant="alpha"), dict(p, clock="2025-02-10")):
                with self.assertRaises(ValueError):
                    render(intent, bad, "en", 1)
            with self.assertRaises(ValueError):
                render(intent, p, "zh", False)
            with self.assertRaises(ValueError):
                parse(render(intent, p, "zh", 0).replace("原榜", "重排后"), "zh")

    def test_preserve_missing_data_and_comparison_scope(self):
        phrases = {
            "wiki_streak": ("后期", "最长", "最早", "留空", "零"),
            "wiki_edit_overlap": ("后期", "有修订", "无修订", "留空"),
            "filings/liquidity_for_reports": ("总资产", "总负债", "分子", "分母", "留空"),
            "filings/capital_change_for_reports": ("上期申报号", "更正待核", "缺", "空"),
        }
        for intent, (source, tool) in BRANCHES.items():
            p = dict(width_days=7, k=20) if source == "growth_top" else dict(report_day="2024-12-31", k=10)
            for variant in (0, 1):
                text = render(intent, p, "zh", variant)
                for term in phrases[tool]:
                    self.assertIn(term, text)


if __name__ == "__main__":
    unittest.main()
