"""Negative controls on directive recognition, chain and source evidence."""
import unittest
from opening_redirect29 import classify,trace,validate

class Tests(unittest.TestCase):
    def setUp(self):
        self.x=dict(page_id=1,rev=44,parent=43,ts='2025-01-27 15:32:33',digest='a',quality='ok',
                    nbytes=13,ties=1,kind='direct')
        self.p=dict(page_id=1,title='Test',rev=44,event_parent=43,event_bytes=13,
                    event_ts=self.x['ts'],nbytes=13,event_hash='a')
        self.e=dict(self.x,entity='revision',action='create',ns=0,title='Test')
        self.s=dict(page_id=1,rev=43,parent=42,ts='2024-01-01 12:00:00',wiki=True,nbytes=18)

    def test_directive_boundary(self):
        self.assertEqual(classify('\ufeff  #rEdIrEcT [[abc#x]]'),('direct','abc','x'))
        self.assertEqual(classify('#redirect [[:A]]')[0],'qualified')
        self.assertEqual(classify('#redirect [[Draft:A]]')[0],'qualified')
        self.assertEqual(classify('A #redirect [[B]]')[0],'no_directive')
        self.assertEqual(classify('<!--x-->#redirect [[B]]')[0],'uncertain')
        self.assertEqual(classify('#redirect [A]')[0],'uncertain')

    def test_complete(self):
        validate(self.p,self.x,[self.e])
        validate(self.p,dict(self.x,kind='qualified'),[self.e])
        self.assertEqual(trace([self.e],44,self.s),('parent_of_first',[44]))
        self.assertEqual(trace([self.e],44,dict(self.e,wiki=True)),('in_chain',[44]))
        self.assertEqual(trace([self.e],44,dict(self.s,rev=1)),('unlinked',[44]))

    def test_unusable_text(self):
        for changes in [dict(kind='uncertain'),dict(ties=2),dict(quality='missing'),dict(digest='')]:
            with self.assertRaises(ValueError):validate(self.p,dict(self.x,**changes),[self.e])

    def test_wrong_candidate(self):
        for changes in [dict(rev=10),dict(event_bytes=12),dict(event_parent=10),dict(event_hash='x')]:
            with self.assertRaises(ValueError):validate(dict(self.p,**changes),self.x,[self.e])

    def test_wrong_event(self):
        for changes in [dict(ns=118),dict(title='Other'),dict(page_id=2),dict(digest='b'),dict(parent=0)]:
            with self.assertRaises(ValueError):validate(self.p,self.x,[dict(self.e,**changes)])

    def test_extra_events(self):
        for changes in [dict(rev=43),dict(entity='page'),dict(ts='2025-02-01 00:00:00')]:
            with self.assertRaises(ValueError):validate(self.p,self.x,[self.e,dict(self.e,**changes)])

    def test_chain(self):
        for extra in [self.e,dict(self.e,rev=43,parent=44),dict(self.e,rev=42),
                      dict(self.e,rev=43,parent=41,ts='2025-01-28 00:00:00')]:
            with self.assertRaises(ValueError):trace([self.e,extra],44,self.s)

if __name__=='__main__':unittest.main()
