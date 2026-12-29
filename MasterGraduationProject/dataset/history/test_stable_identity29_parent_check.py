"""Small fixtures only. No historical partitions or archived output modified."""
import unittest
from stable_identity29_parent_check import parent_role,derive,metrics

class ParentChecks(unittest.TestCase):
    def setUp(self):
        self.stub=dict(rev=12,page_id=1,parent=10,ts='2024-04-01 05:03:00')
        self.event=dict(page_id=2,rev=12,parent=10,title='X',ns=0,ts=self.stub['ts'],
                        source_month='2024-04',source_row=12,nbytes=None,content_hash=None)
        self.row=dict(self.event,entity='revision',action='create',digest=None)
        self.t=dict(self.stub,stub=self.stub,events=[self.event],alternate_rev=8)
        self.prev=dict(page_id=1,rev=12,evidence='other_owner_also_observed')
        self.parent=dict(self.row,rev=10,parent=6,source_row=4,ts='2024-04-01 05:00:00')

    def test_missing_and_distinct_roles(self):
        self.assertEqual(parent_role(self.t,[]),'not_found')
        self.assertEqual(parent_role(self.t,[self.parent]),'parent_matches_event_only')
        self.assertEqual(parent_role(self.t,[dict(self.parent,page_id=1)]),'parent_matches_roster_only')
        self.assertEqual(parent_role(self.t,[dict(self.parent,page_id=4)]),'other_parent_owner')
        self.assertEqual(parent_role(self.t,[self.parent]*2),'multiple_parent_revisions')
        self.assertEqual(parent_role(self.t,[dict(self.parent,ts='2024-05-02')]),'parent_later_than_target')

    def test_earlier_children(self):
        child=dict(self.row,rev=20,parent=12,source_row=14,ts='2024-04-10 00:00:00')
        result=derive({1:self.t},{1:self.prev},[self.parent,self.row,child])
        self.assertEqual(metrics(result)['pre_december_child'],1)
        self.assertEqual(metrics(result)['other_id_child'],1)
        self.assertEqual(metrics(result)['early_clock'],0)

    def test_bad_rows(self):
        for data in [[self.parent],[self.row,self.row],[self.row,self.parent],[dict(self.row,parent=8)],
                     [dict(self.row,ts='2025-02-01 00:00:00',source_month='2025-02')]]:
            with self.assertRaises(ValueError):derive({1:self.t},{1:self.prev},data)

if __name__=='__main__':unittest.main()
