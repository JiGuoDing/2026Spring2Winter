"""Offline mutation checks for the opening tie and archive ownership evidence."""
import unittest
from tail_ties29 import order_pair,check_tie,match_snapshot

class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.root=dict(page_id=4,rev=400,parent=220,ts='2025-01-29 12:00:00',digest='abc',nbytes=6,
                       ties=2,kind='no_directive',quality='ok')
        self.last=dict(self.root,rev=300,parent=400,nbytes=8,digest='bbb')
        self.candidate=dict(page_id=4,rev=300,title='A',nbytes=8,route='candidate_anchor_chain',cohort='reviewed',
                            event_bytes=8,event_hash='bbb',event_parent=400,event_ts=self.root['ts'],
                            review_ts=self.root['ts'],review_hash='bbb',review_rev=300,review_parent=400)
        self.events=[dict(r,entity='revision',action='create',title='A',ns=0,source_row=i)
                     for i,r in enumerate((self.last,self.root))]
        self.rows=[self.last,self.root]

    def test_child_identified_by_parent_edge(self):
        a,b,events=check_tie(self.candidate,self.rows,self.events)
        self.assertEqual([a,b],[self.root,self.last])
        self.assertEqual([e['source_row'] for e in events],[1,0])

    def test_cycle_self_loop_and_unconnected(self):
        for x in [dict(self.root,parent=300),dict(self.root,parent=400),dict(self.root,rev=7)]:
            with self.assertRaises(ValueError):order_pair([x,self.last])
        with self.assertRaises(ValueError):order_pair([self.root,dict(self.last,parent=300)])

    def test_different_time_page_or_hidden(self):
        for change in [dict(ts='2025-01-30 00:00:00'),dict(page_id=8),dict(nbytes=0),
                       dict(quality='missing'),dict(kind='direct'),dict(ties=1),dict(digest=None)]:
            with self.assertRaises(ValueError):order_pair([self.root,dict(self.last,**change)])

    def test_tie_requires_complete_distinct_set(self):
        for rows in [[],[self.root],[self.root,self.root],self.rows+[self.root]]:
            with self.assertRaises(ValueError):order_pair(rows)

    def test_event_mutations(self):
        for change in [dict(page_id=8),dict(digest='bad'),dict(parent=5),dict(ts='2025-01-30 00:00:00'),
                       dict(ns=2),dict(title='B'),dict(nbytes=0),dict(action='delete')]:
            with self.assertRaises(ValueError):
                check_tie(self.candidate,self.rows,[self.events[0],dict(self.events[1],**change)])

    def test_later_revision_or_incomplete(self):
        later=dict(self.events[0],ts='2025-01-30 00:00:00',rev=650)
        for events in (self.events+[later],self.events[1:],self.events+self.events):
            with self.assertRaises(ValueError):check_tie(self.candidate,self.rows,events)

    def test_candidate_not_terminal(self):
        for change in [dict(rev=400),dict(event_hash='x'),dict(review_parent=3),dict(nbytes=12)]:
            with self.assertRaises(ValueError):check_tie(dict(self.candidate,**change),self.rows,self.events)

    def test_cross_snapshot(self):
        stub=dict(self.last,ns=0,title='A')
        roster=dict(stub,is_redirect=False,is_wikitext=True)
        both={'dec01':roster,'jan23':roster}
        archive=dict(self.last,page_id=33)
        probe=dict(page=33,rev=300,ts=stub['ts'],bytes=8,digest='bbb')
        match_snapshot(self.candidate,stub,both,archive,probe)
        for rs,a,p in [({'dec01':roster},archive,probe),(both,dict(archive,digest='x'),probe),
                       (dict(both,jan23=dict(roster,title='B')),archive,probe),(both,archive,dict(probe,page=4))]:
            with self.assertRaises(ValueError):match_snapshot(self.candidate,stub,rs,a,p)

if __name__=='__main__':unittest.main()
