"""Check that questions ask for a complete ranking and use only its public slots."""
from itertools import product
import unittest

from chain.language import BRANCHES, parse, render
from live import language as earlier


class RankedQuestions(unittest.TestCase):
    def test_all_slots_reversible_and_no_overlap(self):
        self.assertEqual(set(map(tuple, BRANCHES.values())), {
            ("growth_top", "wiki_calendar"), ("growth_top", "wiki_edits"),
            ("growth_top", "wiki_contribution"),
            ("filings/working_capital", "filings/balance_for_reports"),
            ("filings/working_capital", "filings/citations_for_reports"),
        })
        seen = set()
        for intent, (source, detail) in BRANCHES.items():
            if source == "growth_top":
                cases = [dict(width_days=w, k=k) for w, k in product((3, 7), (10, 20))]
            else:
                cases = [dict(report_day=d, k=k) for d, k in product(("2023-12-31", "2024-12-31"), (5, 10))]
            for params, lang, variant in product(cases, ("zh", "en"), (0, 1)):
                text = render(intent, params, lang, variant)
                self.assertNotIn(text, seen)
                seen.add(text)
                self.assertNotIn(detail, text)
                self.assertRegex(text, "原榜" if lang == "zh" else "order|original ranking")
                for value in params.values():
                    self.assertIn(str(value), text)
                self.assertEqual(parse(text, lang), (intent, params))
                with self.assertRaises(ValueError):
                    parse(text, "en" if lang == "zh" else "zh")
                with self.assertRaises(ValueError):
                    earlier.parse(text, lang)
                with self.assertRaises(ValueError):
                    parse(earlier.render(source, params, lang, variant), lang)
        self.assertEqual(len(seen), 80)

    def test_no_ids_or_untrusted_inputs(self):
        for intent, (source, _) in BRANCHES.items():
            wiki = source == "growth_top"
            valid = dict(k=10, width_days=3) if wiki else dict(k=5, report_day="2024-12-31")
            for bad in ({}, dict(valid, k=float(valid["k"])), dict(valid, k=True), dict(valid, k=100),
                        dict(valid, page_ids=[19]), dict(valid, reports=[]), dict(valid, tenant="alpha")):
                with self.assertRaises(ValueError):
                    render(intent, bad, "en", 0)
            with self.assertRaises(ValueError):
                render(intent, valid, "zh", False)
            text = render(intent, valid, "zh", 1)
            parse(text, "zh")[1].clear()
            self.assertEqual(parse(text, "zh"), (intent, valid))
            with self.assertRaises(ValueError):
                parse(text.replace("原榜", "重排后"), "zh")

    def test_branch_specific_outputs(self):
        expected = {
            "wiki_calendar": ("日期", "访问量"),
            "wiki_contribution": ("最早", "日期"),
            "wiki_edits": ("UTC", "零", "留空"),
            "filings/balance_for_reports": ("总资产", "总负债", "美元", "差额"),
            "filings/citations_for_reports": ("期末", "固定题库", "定位", "零"),
        }
        for intent, (source, detail) in BRANCHES.items():
            p = dict(k=20, width_days=7) if source == "growth_top" else dict(k=10, report_day="2023-12-31")
            for variant in (0, 1):
                text = render(intent, p, "zh", variant)
                for term in expected[detail]:
                    self.assertIn(term, text)


if __name__ == "__main__":
    unittest.main()
