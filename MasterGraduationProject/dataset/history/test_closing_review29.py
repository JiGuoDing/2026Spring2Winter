from closing_review29 import impacts,Counter
from unittest import TestCase
class Sensitivity(TestCase):
    def setUp(self):
        self.a=(0,0,-1);self.b=(1,0,3)
        self.d={'rows':[dict(cell=k,trial_quota=500000,proposed=1000000,prior_or_active_review=cnt) for k,cnt in [(self.a,52),(self.b,2)]]}
    def test_shift(self):
        a=impacts(self.d,Counter({self.a:50}),Counter({self.a:2,self.b:2}))
        self.assertEqual(a['hold_current']['unknown_review'],50)
        self.assertEqual(a['hold_current_and_prior']['reviewed'],54)
        self.assertGreater(a['hold_current']['reassigned'],0)
        self.assertEqual(sum(x['quota'] for x in a['hold_current_and_prior']['by_cell']),1000000)
    def test_swapped(self):
        self.assertRaises(AssertionError,impacts,self.d,Counter({self.b:50}),Counter({self.a:2,self.b:2}))
    def test_oversight(self):
        self.assertRaises(AssertionError,impacts,self.d,Counter({self.a:50}),Counter())
    def test_already_changed_quota(self):
        self.d['rows'][0]['trial_quota']+=1
        self.assertRaises(AssertionError,impacts,self.d,Counter({self.a:50}),Counter({self.a:2,self.b:2}))
