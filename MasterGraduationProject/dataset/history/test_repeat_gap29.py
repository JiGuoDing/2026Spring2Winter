import unittest
from datetime import datetime,timedelta
from types import SimpleNamespace
from repeat_gap29 import closest,stats,REVIEW

class GapTests(unittest.TestCase):
    def setUp(self):
        self.at=datetime(2025,2,2)
        self.x=SimpleNamespace(user='x',intent='a')
    def row(self,seconds,user='y',intent='b',out='match',action='independent'):
        return self.at-timedelta(seconds=seconds),str(seconds),1,SimpleNamespace(user=user,intent=intent,action=action),out
    def test_reject(self):
        rows=[self.row(0),self.row(-1),self.row(2,user='x'),self.row(3,intent='a'),self.row(10,out='other'),self.row(4,action=REVIEW)]
        self.assertIsNone(closest(self.x,self.at,'match',rows))
    def test_prior_day(self):
        self.assertEqual(closest(self.x,self.at,'match',[self.row(400),self.row(3),self.row(2,user='x')])[0],3)
    def test_boundaries(self):
        a=stats([(v,'a','1->2',1) for v in (90,60,30,0.5,120)])
        self.assertEqual(a['median_seconds'],60)
        self.assertEqual(a['by_seconds']['60'],3)
        self.assertEqual(a['p90_seconds'],120)
