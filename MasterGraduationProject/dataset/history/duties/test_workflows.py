import unittest
from unittest.mock import patch
from duties import catalog
from duties import workflows as w
from duties.wiki import peers as p


class Contract(unittest.TestCase):
    def setUp(self):
        self.args=p.TOOL,p.SCOPE,dict(week_start=p.WEEKS[0]),'2025-02-11T00:00:00Z','beta'

    def test_registry(self):
        self.assertEqual(len(w.PATHS),35)
        for goal,path in w.prior.PATHS.items():
            self.assertEqual(w.PATHS[goal],path)
            self.assertIs(w.service(goal,{}),w.prior)
        self.assertEqual(catalog.describe()['bilingual_days'],18)

    def test_no_execution_without_evidence(self):
        with patch.object(p,'execute') as invoke:
            with self.assertRaises(ValueError):
                w.execute(*self.args[:3],'2025-02-10T23:59:59Z','beta')
            with self.assertRaises(PermissionError):
                w.execute(*self.args[:4],'gamma')
            invoke.assert_not_called()

    def test_actual_order_and_dates(self):
        rows=p.read(p.OUT/(p.WEEKS[0]+'.json'))['record']['tools'][p.TOOL]['rows']
        receipt=dict(first=[r[1:3] for r in rows],second=rows,verified=True,detail_asof='2025-02-11',sql_calls=2)
        with patch.object(p,'execute',return_value=receipt):
            self.assertEqual(w.execute(*self.args)['second'],rows)
            receipt['second']=rows[::-1]
            with self.assertRaises(ValueError):w.execute(*self.args)
            receipt['second']=rows
            receipt['detail_asof']='2025-02-12'
            with self.assertRaises(ValueError):w.execute(*self.args)

    def test_empty_parent(self):
        receipt=dict(first=[],second=[],sql_calls=1,verified=True,detail_asof='2025-02-11',status='empty_parent_skipped')
        with patch.object(p,'execute',return_value=receipt):
            self.assertFalse(w.execute(*self.args)['second'])
            receipt['sql_calls']=2
            with self.assertRaises(ValueError):w.execute(*self.args)
