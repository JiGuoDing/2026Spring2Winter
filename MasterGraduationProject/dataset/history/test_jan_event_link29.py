import unittest
from jan_event_link29 import decide
from jan_ownership29 import identify

class EventLinkTests(unittest.TestCase):
    def setUp(self):
        self.ref=dict(page_id=1,rev=2,ts='2024-02-01 00:00:00',parent=0,nbytes=15,title='A_page')
        self.page=dict(self.ref,verified=True,digest='aaa')
        self.event=dict(self.ref,parent=None,ns=0,title='A page',content_hash='aaa')
    def link(self,events,**extra):
        packet=dict(page_id=1,rev=2,finding=identify(self.ref,events),events=events)
        return decide(dict(self.page,**extra),packet)
    def test_first_version(self):
        self.assertEqual(self.link([self.event]),'same_revision_owner_metadata_and_digest')
    def test_wrong_page(self):
        self.assertEqual(self.link([dict(self.event,page_id=7)]),'owner_differs')
    def test_missing_data(self):
        for change in (dict(content_hash=None),dict(nbytes=None)):
            self.assertEqual(self.link([dict(self.event,**change)]),'event_incomplete')
    def test_alternate_title(self):
        for change in (dict(ns=1),dict(title='B')):
            self.assertEqual(self.link([dict(self.event,**change)]),'check_name_or_namespace_change')
    def test_wrong_content(self):
        for change in (dict(content_hash='bbb'),dict(nbytes=8),dict(parent=3),dict(ts='2024-01-01 00:00:00')):
            self.assertEqual(self.link([dict(self.event,**change)]),'payload_differs')
    def test_missing_or_repeated(self):
        for events in ([],[self.event,self.event]):
            self.assertEqual(self.link(events),'nonunique_or_absent_event')
    def test_unverified(self):
        self.assertEqual(self.link([self.event],verified=False),'snapshot_not_verified')
    def test_wrong_binding(self):
        with self.assertRaises(ValueError):self.link([self.event],page_id=3)
        with self.assertRaises(ValueError):self.link([dict(self.event,rev=3)])
