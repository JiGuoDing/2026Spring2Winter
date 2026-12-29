import json
import unittest
from datetime import datetime
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contract import bind, check_rows

DATA = json.loads((HERE / 'catalog.json').read_bytes())
ENTRIES = DATA['entries']
RULES = json.loads((HERE.parents[1] / 'results/filing_business_v1.json').read_bytes())['report']['rules']
OPEN = datetime(2025, 2, 1)
BASE = dict(tenant='alpha', arrival=OPEN, as_of=OPEN, rules=RULES)


class ContractTests(unittest.TestCase):
    def test_every_example(self):
        for key, entry in ENTRIES.items():
            for case in entry['examples']:
                with self.subTest(key=key):
                    values = case.copy()
                    tenant = values.pop('tenant', 'alpha')
                    stamp = datetime.fromisoformat(values.pop('clock', '2025-02-01').removesuffix('Z'))
                    bound = bind(entry, values, tenant=tenant, arrival=stamp, as_of=stamp, rules=RULES)
                    self.assertEqual(bound.keys(), entry['inputs'].keys())

    def test_context(self):
        q = ENTRIES['filings/latest_report']
        for args in ({'clock': OPEN}, {'tenant': 'beta'}):
            with self.assertRaises(ValueError):
                bind(q, args, **BASE)
        with self.assertRaises(PermissionError):
            bind(ENTRIES['growth_top'], {}, **dict(BASE, tenant='gamma'))
        with self.assertRaises(PermissionError):
            bind(q, {}, **dict(BASE, tenant='beta', arrival=datetime(2025, 2, 22)))

    def test_snapshot(self):
        later = datetime(2025, 2, 2, 12)
        for name, opts in [('rolling/coverage_flow', dict(arrival=later, as_of=later)),
                           ('category_counts', dict(arrival=later, as_of=later)),
                           ('growth_top', dict(as_of=later))]:
            q = ENTRIES[name]
            with self.assertRaises(ValueError):
                bind(q, q['examples'][0], **dict(BASE, **opts))
        q = ENTRIES['category_counts']
        self.assertEqual(bind(q, {'k': 3}, **dict(BASE, arrival=later)), {'k': 3})

    def test_parameters(self):
        q = ENTRIES['growth_top']
        for override in ({'k': True}, {'k': 0}, {'split': '2025-01-26'},
                         {'stop': '2025-02-01'}, {'start': '2025-01-31'}):
            with self.assertRaises(ValueError):
                bind(q, dict(q['examples'][0], **override), **BASE)

    def test_unknown_and_duplicate_output(self):
        q = ENTRIES['filings/asset_changes']
        cols = [(c['sql_name'], c['type']) for c in q['outputs']]
        self.assertEqual(len({c['name'] for c in q['outputs']}), len(cols))
        self.assertLess(len(set(cols)), len(cols))
        check_rows(q, cols, [])
        item = ['1', OPEN.date(), None, False, None, 10**16, None, None]
        check_rows(q, cols, [item])
        for schema, value in [(cols[::-1], []), (cols, [item[:-1]]), (cols, [item[:-1]+[True]])]:
            with self.assertRaises(ValueError):
                check_rows(q, schema, value)

    def test_true_order_dependencies(self):
        self.assertIsNone(ENTRIES['check_then_rank']['optional_followup'])
        self.assertIsNone(ENTRIES['audience/leader_sensitivity']['optional_followup'])
        self.assertEqual(ENTRIES['rank_then_check']['optional_followup']['parent'], 'growth_top')


if __name__ == '__main__':
    unittest.main()
