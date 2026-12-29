from check_union29 import validate,read,R
from frame_strata29 import AGES
import unittest

class UnionTests(unittest.TestCase):
    def setUp(self):
        self.doc=read(R/'frame_proposal29_060.json')
        self.check=read(R/'opening_late29_060.json')
        rows=self.doc['trial']['rows']
        self.a=dict(original=[6945523,6945523],redirects=self.check['roles']['redirect_evidence'],
                    collisions=dict(page_id=0,title=0,rev=0),remain=[],added=[])
        for x in rows:
            age,size,heat=x['cell']
            self.a['remain'].append([AGES[age],size+1,None if heat==-1 else heat,x['proposed']-x['added']])
            if x['added']:self.a['added'].append([x['cell'],x['added']])
    def check_rows(self):validate(self.a,self.doc,self.check)
    def test_normal(self):self.check_rows()
    def test_collision(self):
        self.a['collisions']['title']+=1
        self.assertRaises(AssertionError,self.check_rows)
    def test_switch_cells(self):
        self.a['remain'][0][-1]+=1
        self.a['remain'][1][-1]-=1
        self.assertRaises(AssertionError,self.check_rows)
    def test_missing_redirect(self):
        self.a['redirects']-=1
        self.assertRaises(AssertionError,self.check_rows)
    def test_quota(self):
        self.doc['trial']['rows'][2]['trial_quota']+=1
        self.assertRaises(AssertionError,self.check_rows)
