import unittest
from feb_successors29 import link
from opening_roles29 import role

class Evidence(unittest.TestCase):
    def setUp(self):
        self.first=dict(page_id=2,rev=10)
        self.next=dict(page_id=2,rev=11,parent=10,ts='2025-02-01 00:00:00')
        self.last=dict(page_id=2,rev=12,parent=11,ts='2025-02-02')
        self.rows={11:[self.next],12:[self.last]}
    def test_chain(self):
        self.assertEqual(link(self.first,self.last,self.rows)[0],'later_descendant')
        self.assertEqual(link(self.first,self.next,self.rows)[0],'direct_child')
        self.assertEqual(link(self.first,self.last,{12:[self.last]})[0],'missing_revision')
    def test_hold(self):
        for change,expected in [({'parent':12},'cycle'),({'page_id':3},'different_owner'),({'ts':'2025-01-31'},'time_conflict')]:
            revs={11:[dict(self.next,**change)],12:[self.last]}
            self.assertEqual(link(self.first,self.last,revs)[0],expected)
    def test_no_replacement(self):
        self.assertEqual(role(dict(self.first,body='february_revision_mismatch'),{},{}),'unresolved')
    def test_exact_redirect_requires_matching_evidence(self):
        item=dict(self.first,body='february_redirect_marker')
        source=dict(self.first,assessment='redirect_marker',event_digest_verified=True,index_title_matches=True,
                    ts='2025-01-31',kind='qualified',digest='x')
        self.assertEqual(role(item,{},{2:source}),'redirect_evidence')
        for k,v in [('rev',11),('digest',None),('ts','2025-02-01'),('event_digest_verified',False),('kind','no_directive')]:
            with self.assertRaises(ValueError):role(item,{},{2:dict(source,**{k:v})})
if __name__=='__main__':unittest.main()
