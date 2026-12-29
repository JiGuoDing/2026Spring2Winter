"""Exhaust text and parameter combinations against the SQL, not the renderer."""
from itertools import product
from pathlib import Path
import json
import re
import unittest

from expanded import language as old
from unified import language as first
from live.language import BRIEFS, parse, render

SQL = Path(__file__).resolve().parents[1] / "business"
CATALOG = json.loads((SQL / "catalog/catalog.json").read_bytes())["entries"]
PARAMS = dict(k=(10, 20), prefix=("A", "S"), min_days=(2,), min_members=(2, 3),
              threshold=(5, 10), min_bytes=(2048, 4096), width_days=(3, 7))


def slots(tool):
    fields = set(re.findall(r"\$(\w+)", (SQL / (tool + ".sql")).read_text(encoding="utf8")))
    result = fields - {"start", "split", "stop"}
    if "start" in fields:
        result.add("width_days")
    return result


class LiveQuestions(unittest.TestCase):
    def test_all_questions_unique_and_reversible(self):
        texts = set()
        for (lang, text), (intent, params) in first._REVERSE.items():
            self.assertEqual(parse(text, lang), (intent, params))
            follows = [False, True] if intent in first._FOLLOW else [False]
            self.assertIn(text, [render(intent, params, lang, v, f)
                                 for v, f in product((0, 1), follows)])
            texts.add(text)
        known = {intent for intent, _ in first._REVERSE.values()}
        names = (CATALOG.keys() - known) | BRIEFS.keys()
        self.assertEqual(len(known | names), 72)
        for name in names:
            fields = sorted(set().union(*(slots(step) for step in BRIEFS.get(name, [name]))))
            for values in product(*(PARAMS[key] for key in fields)):
                params = dict(zip(fields, values))
                for lang, variant in product(("zh", "en"), (0, 1)):
                    text = render(name, params, lang, variant)
                    self.assertNotIn(text, texts)
                    texts.add(text)
                    self.assertEqual(parse(text, lang), (name, params))
                    with self.assertRaises(ValueError):
                        parse(text, "en" if lang == "zh" else "zh")
        self.assertEqual(len(texts), 1008)

    def test_all_formerly_static_time_contracts(self):
        count = 0
        for name, spec in CATALOG.items():
            deps = set(spec["dependencies"])
            if not deps & {"tokens", "cells", "pairs", "edit_size"} and name != "extended/ref_per_size":
                continue
            count += 1
            params = {key: PARAMS[key][0] for key in slots(name)}
            for lang, variant in product(("zh", "en"), (0, 1)):
                text = render(name, params, lang, variant)
                def phrase(zh, en):
                    self.assertIn(zh if lang == "zh" else en, text)
                if "tokens" in deps:
                    phrase("提问时", "request arrival")
                    phrase("不沿用", "earlier" if "earlier" in text else "carry")
                    if "pages" in deps:
                        phrase("期初标题", "opening titles")
                if "cells" in deps:
                    phrase("期初页号和标题", "opening IDs and titles")
                if "start" in spec["inputs"]:
                    self.assertIn("3" if "split" in spec["inputs"] else "6", text)
                if name == "extended/ref_per_size":
                    phrase("长度未知", "unknown length")
                if "tokens" in deps or "cells" in deps or name == "extended/ref_per_size":
                    with self.assertRaises(ValueError):
                        parse(old.render(name, params, lang, variant), lang)
        self.assertEqual(count, 32)

    def test_two_table_bindings_and_growth_intersection(self):
        self.assertEqual(BRIEFS, {
            "traffic_brief": ["growth_top", "rolling/rank_turnover"],
            "outreach_brief": ["growth_top", "audience/half_reach"],
            "editing_brief": ["edit_days", "repeat_edits"],
            "coverage_brief": ["extended/daily_coverage", "extended/unmatched_runs"],
            "topics_brief": ["category_counts", "extended/singleton_categories"],
        })
        params = dict(width_days=7, k=20)
        for variant in (0, 1):
            zh = render("traffic_brief", params, "zh", variant)
            en = render("traffic_brief", params, "en", variant)
            for term in ("两张表", "后期", "顺序", "页号"):
                self.assertIn(term, zh)
            for term in ("two tables", "later", "growth order", "IDs"):
                self.assertIn(term, en)
            for lang in ("zh", "en"):
                others = render("outreach_brief", params, lang, variant)
                self.assertIn("一半" if lang == "zh" else "half", others)
        for bad in [dict(k=20), dict(params, k=20.0), dict(params, width_days=6),
                    dict(params, tenant="alpha"), dict(params, width_days=True)]:
            with self.assertRaises(ValueError):
                render("traffic_brief", bad, "en", 0)
        for v, follow in [(True, False), (0, 0), (0, True)]:
            with self.assertRaises(ValueError):
                render("traffic_brief", params, "en", v, follow)


if __name__ == "__main__":
    unittest.main()
