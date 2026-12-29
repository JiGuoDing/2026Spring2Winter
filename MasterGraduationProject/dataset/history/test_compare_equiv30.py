import unittest
from compare_equiv30 import find,reference,lineage,FP,IGNORED
class Inputs(unittest.TestCase):
    def test_ignore_observed(self):
        s={'tool':'a','bindings':{'k':1},'rows':[[4]],'status':'ok','columns':['v'],'reference_sha256':'a'}
        r=dict(tenant='alpha',scope='wiki')
        a=reference(r,s,[('x','y')])
        self.assertEqual(a,reference(r,s|dict(rows=[],status='empty',reference_sha256='b',sql_ms=0),[('x','y')]))
        self.assertNotEqual(a,reference(r,s|dict(bindings={'k':2}),[('x','y')]))
        self.assertNotEqual(a,reference(r,s,[('x','z')]))
        self.assertNotEqual(a,reference(r|dict(tenant='beta'),s,[('x','y')]))
    def test_match_same_source(self):
        hist={('u','other'):('1','foo'),('v','same'):('2','foo')}
        r=dict(user='u',intent='same')
        self.assertEqual(find(hist,r),(('2','foo'),None))
        hist['v','different']=('3','bar')
        self.assertEqual(find(hist,r),(('3','bar'),('3','bar')))
    def test_earlier_nonmatching_output_not_ignored(self):
        self.assertEqual(find({('x','a'):('1','same'),('v','b'):('2','different')},
                              dict(user='n',intent='other'))[1],('2','different'))
    def test_native_integer(self):
        self.assertNotEqual(FP([[2**53]]),FP([[2**53+1]]))
        self.assertNotEqual(FP([[1]]),FP([[True]]))
        self.assertNotEqual(FP([[1,2]]),FP([[2,1]]))
    def test_missing_lineage(self):
        r=dict(intent='filings/capital_balance',steps=['filings/working_capital','filings/balance_for_reports'])
        p=dict(rows=[['A','1',100],['B','2',500]],tool=r['steps'][0])
        s=dict(tool=r['steps'][1],bindings={'reports':[['A','1'],['B','2']]})
        lineage(r,p,s)
        s['bindings']['reports'].reverse()
        self.assertRaises(AssertionError,lineage,r,p,s)
    def test_no_unregistered_independent_pair(self):
        r=dict(intent='invented',steps=['edit_days','repeat_edits'],action='independent')
        p=dict(rows=[[1]],tool=r['steps'][0])
        self.assertRaises(AssertionError,lineage,r,p,dict(tool=r['steps'][1]))
