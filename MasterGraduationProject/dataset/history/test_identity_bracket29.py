from identity_bracket29 import category
import unittest
class TestLater(unittest.TestCase):
    x=dict(page_id=1,opening_rev=8,jan_rev=8,jan_ns=0,jan_title='A',jan_bytes=14)
    z=dict(page_id=1,ns=0,title='A',is_redirect=False,is_wikitext=True,nbytes=14,rev=8)
    def test_compare(self):
        self.assertEqual(category(self.x,self.z),'same_revision_label_length')
        self.assertEqual(category(self.x,dict(self.z,nbytes=13)),'same_revision_size_differs')
        self.assertEqual(category(self.x,dict(self.z,title='B')),'same_revision_labels_differ')
        self.assertEqual(category(self.x,dict(self.z,rev=7)),'revision_differs')
        self.assertEqual(category(dict(self.x,jan_rev=7),self.z),'same_opening_revision_only')
    def test_no_carryover(self):
        self.assertEqual(category(self.x,None),'absent')
        self.assertEqual(category(self.x,dict(self.z,is_redirect=True)),'redirect')
        self.assertEqual(category(self.x,dict(self.z,ns=1)),'not_main')
        self.assertEqual(category(dict(self.x,opening_rev=None),self.z),'no_opening_revision')
        with self.assertRaises(AssertionError):category(self.x,dict(self.z,page_id=2))
if __name__=='__main__':unittest.main()
