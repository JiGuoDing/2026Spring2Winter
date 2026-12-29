import unittest
from identity_changes29 import trace
class CheckPath(unittest.TestCase):
    x=dict(page_id=3,opening_rev=7,later_rev=9)
    e=dict(page_id=3,entity='revision',action='create',rev=9,parent=7,ts='2025-02-01 01:00:00')
    def test_linkage(self):
        self.assertEqual(trace(self.x,[self.e]),'direct')
        self.assertEqual(trace(self.x,[dict(self.e,parent=8),dict(self.e,rev=8)]),'multi_edit')
        self.assertEqual(trace(self.x,[dict(self.e,parent=8)]),'missing_link')
        self.assertEqual(trace(self.x,[dict(self.e,parent=8),dict(self.e,rev=8,ts='2025-02-01 02:00:00')]),'clock_conflict')
    def test_ambiguity(self):
        self.assertEqual(trace(self.x,[self.e,self.e]),'repeated_revision')
        self.assertEqual(trace(self.x,[self.e,dict(self.e,rev=10)]),'branch')
        self.assertEqual(trace(self.x,[dict(self.e,parent=9)]),'cycle')
        with self.assertRaises(AssertionError):trace(self.x,[dict(self.e,page_id=4)])
if __name__=='__main__':unittest.main()
