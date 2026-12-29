import unittest
from frame_bridge30 import owner_pre,role_diag,trial,N
class Caution(unittest.TestCase):
    def setUp(self):
        self.x=dict(same_head=True,jan_stub_exact=True,separation='quiet_two_heads',roster_conflict=False,
            activity=[],issues=[],direct_children=[],log_ids=[],alternate_stub=False,alternate_dec='absent',
            alternate_jan='absent')
        self.redirect=self.x|dict(alternate_dec='redirect',alternate_jan='redirect',alternate_stub=True,
            alternate_stub_older=True,alternate_same_as_own_january_head=True)
        self.r=dict(role='ordinary',body_verified=False,approved_for_sampling=False,page_id=12,rev=11,
            january=dict(identity_support=True),february=dict(barriers=[],later_role_evidence='ordinary',
            name_owners=[12],revision_owners=[12],page=[dict(page_id=12,rev=11,ns=0,is_redirect=False)]))
    def test_alternates(self):
        self.assertEqual(owner_pre(self.x),'absent_in_both')
        self.assertEqual(owner_pre(self.redirect),'older_redirect')
        for change in [dict(alternate_stub_older=False),dict(alternate_jan='nonredirect'),
                       dict(alternate_dec='other_namespace'),dict(alternate_same_as_own_january_head=False)]:
            self.assertEqual(owner_pre(self.redirect|change),'hold_other_alternate')
    def test_guard(self):
        for change in [dict(activity=[1]),dict(issues=['different']),dict(roster_conflict=True)]:
            self.assertRaises(AssertionError,owner_pre,self.x|change)
        self.assertEqual(owner_pre(self.x|dict(separation='active')),'hold_activity')
    def test_no_older_revision(self):
        self.assertEqual(role_diag(self.r,False),'later_ordinary')
        self.assertRaises(AssertionError,role_diag,self.r,True)
        self.r['february']['page'][0]['rev']+=1
        self.assertRaises(AssertionError,role_diag,self.r,False)
    def test_no_change_on_listing_alone(self):
        self.r['role']=None
        for listed in (False,True):
            self.assertEqual(role_diag(self.r,listed),'identity_only')
        self.r['january']['identity_support']=False
        self.assertEqual(role_diag(self.r,True),'identity_open')
    def test_seat_conservation(self):
        base={(r,z,h):20000 for r in range(5) for z in range(3) for h in (-1,1,2,3,4)}
        t=trial(base,{(0,0,-1):-21})
        self.assertEqual(sum(r['delta'] for r in t['cells']),0)
        self.assertEqual(t['quota'],N)
        self.assertEqual(t['unknown_heat'],300000-21)
        self.assertRaises(AssertionError,trial,base,{(0,0,0):1})
