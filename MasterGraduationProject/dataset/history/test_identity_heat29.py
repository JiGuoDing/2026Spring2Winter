import unittest
from identity_heat29 import evaluate
class TestHeat(unittest.TestCase):
    x=dict(page_id=1,jan_rev=8,jan_bytes=22,identity_check=False,in_fixed=False)
    r=dict(page_id=1,same_basis=True,finding='consistent',last_day=None,other_id=0,heat_band=1,visits=10,observed_days=60,conflicts='')
    body=dict(page_id=1,kind='no_directive',verified=True,ts='2025-01-01 00:00:00',rev=8,nbytes=22)
    spec=dict(age_days=[1,7,30,90],bytes=[4096,65536],views=[1,60,600,6000])
    def test_missing(self):
        self.assertEqual(evaluate(self.x,self.r,self.body,self.spec)[1],(3,0,1))
        self.assertEqual(evaluate(self.x,dict(self.r,other_id=1,heat_band=None),self.body,self.spec)[1],(3,0,-1))
        with self.assertRaises(AssertionError):evaluate(self.x,dict(self.r,observed_days=59),self.body,self.spec)
    def test_hold(self):
        self.assertEqual(evaluate(dict(self.x,in_fixed=True),self.r,self.body,self.spec),('earlier_hold',None))
        self.assertEqual(evaluate(self.x,dict(self.r,conflicts='revision'),self.body,self.spec),('conflict',None))
        self.assertEqual(evaluate(self.x,dict(self.r,same_basis=False),self.body,self.spec),('needs_traffic_review',None))
if __name__=='__main__':unittest.main()
