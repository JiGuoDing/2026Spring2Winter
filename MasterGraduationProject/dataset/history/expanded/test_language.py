"""Question round trips and semantics that differ across similar queries."""

from itertools import product
from pathlib import Path
import re
import unittest

from unified import language as legacy
from expanded.language import parse, render


SQL = Path(__file__).resolve().parents[1] / "business"
VALUES = dict(k=(10, 20), prefix=("A", "S"), min_days=(2,), min_members=(2, 3),
              threshold=(5, 10), min_bytes=(2048, 4096), width_days=(3, 7))


class Questions(unittest.TestCase):
    def test_all_direct_sql_parameters_and_wordings(self):
        # Derive the slot set independently from the original SQL placeholders.
        old = {intent for intent, _ in legacy._REVERSE.values()}
        texts = {text for _, text in legacy._REVERSE}
        count = combinations = 0
        for path in SQL.glob("**/*.sql"):
            name = path.relative_to(SQL).with_suffix("").as_posix()
            if name in old:
                continue
            count += 1
            fields = set(re.findall(r"\$(\w+)", path.read_text(encoding="utf8")))
            names = fields - {"start", "split", "stop"}
            if "start" in fields:
                names.add("width_days")
            slots = {key: VALUES[key] for key in sorted(names)}
            for values in product(*slots.values()):
                params = dict(zip(slots, values))
                combinations += 1
                for lang, variant in product(("zh", "en"), (0, 1)):
                    text = render(name, params, lang, variant)
                    self.assertNotIn(text, texts)
                    texts.add(text)
                    self.assertEqual(parse(text, lang), (name, params))
                    with self.assertRaises(ValueError):
                        parse(text, "en" if lang == "zh" else "zh")
                    for key, value in params.items():
                        if key == "width_days" and "split" not in fields:
                            value *= 2
                        self.assertRegex(text, rf"(?<!\d){value}(?!\d)")
        self.assertEqual((count, combinations, len(texts)), (52, 174, 944))

    def test_legacy_unchanged(self):
        for (lang, text), (intent, params) in legacy._REVERSE.items():
            self.assertEqual(parse(text, lang), (intent, params))
            follows = (False, True) if intent in legacy._FOLLOW else (False,)
            self.assertIn(text, [render(intent, params, lang, v, f)
                                 for v, f in product((0, 1), follows)])

    def test_distinguish_parent_scope_and_snapshots(self):
        p = {"width_days": 3}
        within = render("extended/byte_changes", p, "zh", 0)
        before = render("versions/revision_changes", p, "zh", 0)
        self.assertIn("只与窗口内", within)
        self.assertIn("父版本可在窗口之前", before)
        prefix = render("prefix_roots", dict(p, prefix="A"), "zh", 1)
        self.assertIn("期初标题", prefix)
        for variant in (0, 1):
            args = dict(p, threshold=5)
            self.assertIn("请求到达时", render("rolling/attention_by_refs", args, "zh", variant))
            self.assertIn("request arrival", render("rolling/attention_by_refs", args, "en", variant))

    def test_reject_unknown_fields_ranges_and_changed_questions(self):
        good = dict(width_days=3, k=20, min_days=2)
        bad = [{"k": 20}, dict(good, width_days=6), dict(good, k=20.0),
               dict(good, min_days=True), dict(good, tenant="alpha")]
        for params in bad:
            with self.assertRaises(ValueError):
                render("repeat_leaders", params, "en", 0)
        for variant, follow in [(0, 0), (1, True), (True, False)]:
            with self.assertRaises(ValueError):
                render("repeat_leaders", good, "zh", variant, follow)
        original = render("repeat_leaders", good, "zh", 0)
        with self.assertRaises(ValueError):
            parse(original.replace("至少", "至多"), "zh")
        parse(original, "zh")[1].clear()
        self.assertEqual(parse(original, "zh"), ("repeat_leaders", good))


if __name__ == "__main__":
    unittest.main()
