import unittest
from queue_review29 import compare
from archive_components29 import manifest

class Review(unittest.TestCase):
    def setUp(self):
        self.a=dict(page_id=1,rev=6,ts='2025-01-21',parent=2,nbytes=5,digest='00bc',verified=True)
        self.b=dict(page_id=1,rev=6,stub=self.a.copy(),stub_digest='bc',event_check='different_event_owner')
    def test_compare(self):
        self.assertEqual(compare(self.a,self.b),'snapshot_consistent')
        self.assertEqual(self.b['event_check'],'different_event_owner')
        self.assertEqual(compare(dict(self.a,parent=1),self.b),'stub_metadata_differs')
        self.assertEqual(compare(dict(self.a,digest='ac'),self.b),'stub_digest_differs')
        self.assertEqual(compare(dict(self.a,verified=False),self.b),'snapshot_review')
    def test_changed_id_or_rev(self):
        for k in ('page_id','rev'):
            with self.assertRaises(ValueError):compare(dict(self.a,**{k:9}),self.b)
    def test_posix_components(self):
        self.assertEqual(manifest({'a/z.json':'x','a.json':'y'}),b'x  a/z.json\ny  a.json\n')
if __name__=='__main__':unittest.main()
