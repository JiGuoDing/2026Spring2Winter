import tempfile
import unittest
from pathlib import Path

import brief


class BriefTest(unittest.TestCase):
    def test_signatures_and_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, cases = brief.scenarios(Path(tmp))
            previous = brief.fetch(old)
            for scenario in [old, *cases]:
                ev = brief.fetch(scenario)
                self.assertEqual(brief.reference(scenario), ev['series'])
            found = {x.name: brief.changed(previous, brief.fetch(x)) for x in cases}
            self.assertEqual(['sales', 'summary'], found['sales_row'])
            self.assertEqual(['customer', 'summary'], found['refund_row'])
            self.assertEqual(['operations', 'summary'], found['inventory_note'])
            self.assertEqual([], found['no_effect'])

    def test_invalid_repair_falls_back_and_keeps_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, cases = brief.scenarios(Path(tmp))
            ev = brief.fetch(old)
            initial = {k: 'Existing paragraph has valid structural length.' for k in brief.KEYS}
            def call(keys, new):
                return ('{}' if len(keys) > 1 else '{"summary":"Replacement paragraph is long enough to pass."}', 100, 50)
            r = brief.arm(cases[0], 'repair', ev, initial, call)
            self.assertEqual('hybrid',r['fallback'])
            self.assertEqual(2,len(r['calls']))
            self.assertEqual(100,sum(c['output'] for c in r['calls']))

    def test_duplicates_and_missing_section_are_rejected(self):
        self.assertIsNone(brief.parse('{"summary":"A suitably long answer.","summary":"A second suitably long answer."}', ['summary']))
        self.assertIsNone(brief.parse('{"other":"A suitably long answer."}', ['summary']))
