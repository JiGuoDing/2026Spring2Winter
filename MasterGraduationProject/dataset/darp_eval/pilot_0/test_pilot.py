import tempfile
import unittest
from pathlib import Path

import pilot as p


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.old, cls.cases = p.fixtures(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def response(self, inputs, case):
        return p.render_for_test(inputs, case)

    def test_all_arms_match_independent_oracle(self):
        seed = p.seed(self.old, self.response)
        for case in self.cases:
            with self.subTest(case=case.name):
                expected = p.oracle(case)
                a = p.run_arm(case, seed, self.response, repair=False)
                b = p.run_arm(case, seed, self.response, repair=True)
                self.assertEqual(expected, p.parse_answer(a['answer'], case))
                self.assertEqual(expected, p.parse_answer(b['answer'], case))
                self.assertEqual(None if case.native else [], p.evaluate(case, b, seed)['missed'])
                self.assertEqual([], p.evaluate(case, b, seed)['drift'])
                self.assertEqual(a['status'], 'published')
                self.assertEqual(b['status'], 'published')

    def test_expected_fixture_effects(self):
        seed = p.seed(self.old, self.response)
        cases = {x.name:x for x in self.cases}
        for name, expected in {'threshold':['sales','summary'], 'rebind':['sales'],
                               'fact':['refunds'], 'no_change':[]}.items():
            with self.subTest(case=name):
                b = p.run_arm(cases[name], seed, self.response, repair=True)
                self.assertEqual(expected, b['changed'])
                self.assertEqual(not expected, not b['calls'])
        for name in ('q151', 'q177'):
            b = p.run_arm(cases[name], seed, self.response, repair=True)
            self.assertEqual('unsupported_topology', b['fallback'])
            self.assertEqual(1, len(b['calls']))

    def test_unknown_interval_and_publication_race(self):
        seed = p.seed(self.old, self.response)
        c = self.cases[0]
        unknown = p.run_arm(c, seed, self.response, repair=True, interval_complete=False)
        self.assertEqual('unknown_interval', unknown['fallback'])
        self.assertEqual(p.oracle(c), p.parse_answer(unknown['answer'], c))
        for arm in (True, False):
            race = p.run_arm(c, seed, self.response, repair=arm, advance=True)
            self.assertEqual('not_published', race['status'])
            self.assertIsNone(race['answer'])

    def test_native_events_change_month_and_unedited_region_membership(self):
        month, region = self.cases[-2:]
        prev = lambda case: p.oracle(p.Case(case.name, p.BASE, self.old.version))[case.name]
        self.assertNotEqual(prev(month).split(':')[0], p.oracle(month)['q151'].split(':')[0])
        with p.connect(p.BASE) as left, p.connect(region.db) as right:
            a, b = (dict(p.native_evidence(c, 'q177')) for c in (left, right))
        old = {x.split(':')[0] for x in prev(region).split(',')}
        new = {x.split(':')[0] for x in p.oracle(region)['q177'].split(',')}
        self.assertEqual({'RG02'}, {k for k in a if a[k] != b[k]})
        self.assertTrue(any(a[k] == b[k] for k in old ^ new))

    def test_bad_model_output_is_charged_before_fallback(self):
        seed = p.seed(self.old, self.response)
        c = self.cases[0]
        bad = p.run_arm(c, seed, lambda *a: ('{}', 11, 7, 0), repair=True)
        self.assertEqual('not_published', bad['status'])
        self.assertEqual(2, len(bad['calls']))
        self.assertEqual(36, sum(x['prompt_tokens']+x['completion_tokens'] for x in bad['calls']))
        responses = iter([('{}', 11, 7, 0)])
        def fail_once(inputs, case):
            return next(responses, None) or self.response(inputs, case)
        repaired = p.run_arm(c, seed, fail_once, repair=True)
        self.assertEqual('invalid_repair', repaired['fallback'])
        self.assertEqual(p.oracle(c), p.parse_answer(repaired['answer'], c))
        self.assertEqual(17, sum(x['completion_tokens'] for x in repaired['calls']))


if __name__ == '__main__':
    unittest.main()
