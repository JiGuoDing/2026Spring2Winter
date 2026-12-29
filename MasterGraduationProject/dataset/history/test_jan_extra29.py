import unittest
from jan_extra29 import cut,groups,verdict

class ExtraEvidenceTests(unittest.TestCase):
    def test_cached_interval_and_gap(self):
        a,b,c=[dict(source=8,xml='sample',start=9*i,end=9*i+3,pages=[11+i]) for i in range(3)]
        b['cached']='j29_0001'
        merged=groups(dict(blocks=[a,b,c]),30)
        self.assertEqual(len(merged),1)
        self.assertEqual(cut(b'BZh1'+14*b'x'+b'BZh2',merged[0]),[(0,b'BZh1',[11]),(18,b'BZh2',[13])])
        with self.assertRaises(AssertionError):cut(b'BZh1',merged[0])

    def test_title_and_ownership(self):
        p=dict(page_id=6,rev=99,title='T',cohort='original',nbytes=7)
        t=dict(p,previous='absent')
        x=dict(p,parent=0,quality='ok',digest='abc',ts='2025-01-01 00:00:00',verified=True,reason='ok',kind='no_directive')
        self.assertEqual(verdict(t,x,p),'text_checked')
        self.assertEqual(verdict(dict(t,title='P'),x,p),'hold_title')
        self.assertEqual(verdict(dict(t,previous='different_revision'),x,p),'hold_revision_conflict')
        self.assertEqual(verdict(t,dict(x,verified=False,reason='namespace_mismatch'),p),'snapshot_namespace_mismatch')
        with self.assertRaises(AssertionError):verdict(t,dict(x,rev=98),p)
        with self.assertRaises(AssertionError):verdict(t,dict(x,page_id=7),p)

    def test_previously_unreadable(self):
        p=dict(page_id=7,rev=101,title='T',cohort='guard',nbytes=7,review_ts=None,review_parent=0,
               review_hash=None,review_rev=101)
        x=dict(p,parent=0,quality='ok',digest='abc',ts='2025-01-01 00:00:00',verified=True,reason='ok',kind='no_directive')
        self.assertEqual(verdict(dict(p,previous='unreadable'),x,p),'review_mismatch')
