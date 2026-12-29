from visibility30 import checked,args_for,URL
from redirect_table30 import parse,PREFIX
import unittest
class Public(unittest.TestCase):
    def record(self):
        return dict(url=URL,params=args_for([13,17]),data=dict(query=dict(badrevids=[dict(revid=13),dict(revid=17)])))
    def test_exact(self):
        self.assertEqual(checked(self.record(),[13,17])[17]['status'],'badrevids')
    def test_incomplete(self):
        r=self.record();r['data']['query']['badrevids'].pop()
        self.assertRaises(AssertionError,checked,r,[13,17])
    def test_error(self):
        r=self.record();r['status']=429
        self.assertRaises(AssertionError,checked,r,[13,17])
    def test_conflict(self):
        r=self.record();r['data']['query']['pages']=[dict(revisions=[dict(revid=13)])]
        self.assertRaises(AssertionError,checked,r,[13,17])
    def test_order(self):
        self.assertRaises(AssertionError,checked,self.record(),[17,13])
class Redirect(unittest.TestCase):
    def setUp(self):
        self.line=PREFIX+b"(10,0,'O\\'Neill','',''),(11,-1,'A,()',NULL,NULL);"
        self.end=b'-- Dump completed on 2025-02-01  9:35:56'
    def test_literals(self):
        n,m,footer=parse([self.line,self.end],{10})
        self.assertEqual((n,set(m)),(2,{10}))
        self.assertFalse(m[10]['has_fragment'])
    def test_duplicate(self):
        self.assertRaises(ValueError,parse,[self.line,self.line,self.end],{11})
    def test_truncated(self):
        self.assertRaises(ValueError,parse,[self.line],{10})
        self.assertRaises(ValueError,parse,[self.line[:-1],self.end],{10})
    def test_other(self):
        self.assertRaises(ValueError,parse,[self.line.replace(b'redirect',b'other'),self.end],{10})
