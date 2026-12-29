import unittest
from xml.etree import ElementTree as ET
from queue_jan_evidence29 import compare,parse_page,relation

class TestQueueEvidence(unittest.TestCase):
    def setUp(self):
        self.t=dict(page_id=100,rev=1000,title='A_page',parent=999,nbytes=55,ts='2024-06-15 01:02:03',
                    expected_digest='abcd',alternate_rev=1000,prior_quality='missing')
        self.s=dict(self.t,digest='abcd',model='wikitext',redirect=False,ns=0)
        self.e=dict(self.t,content_hash='abcd',title='A page',ns=0)

    def test_complete(self):
        for prior in ('abcd',None):
            k,c=compare(dict(self.t,expected_digest=prior),self.s,[self.e])
            self.assertEqual(k,'same_owner_name_metadata_and_digest')
            self.assertTrue(all(c.values()))

    def test_not_substituted(self):
        self.assertEqual(relation(self.t),'same_revision_unreadable')
        self.assertEqual(relation(dict(self.t,alternate_rev=1001)),'different_revision')
        self.assertEqual(relation(dict(self.t,alternate_rev=None)),'no_opening')
        self.assertEqual(relation(dict(self.t,prior_quality='ok')),'same_revision_needs_review')

    def test_event_ambiguity(self):
        self.assertEqual(compare(self.t,self.s,[])[0],'no_revision_event')
        self.assertEqual(compare(self.t,self.s,[self.e,self.e])[0],'multiple_revision_events')
        for field,change,status in [
            ('page_id',101,'different_event_owner'),('title','B','name_or_namespace_differs'),
            ('parent',990,'timestamp_or_parent_mismatch'),('ts','2024-06-15 01:02:04','timestamp_or_parent_mismatch'),
            ('ns',1,'name_or_namespace_differs'),('nbytes',None,'event_payload_incomplete'),
            ('content_hash',None,'event_payload_incomplete'),('content_hash','xyz','event_content_mismatch'),
            ('nbytes',123,'event_content_mismatch')]:
            event={**self.e,field:change}
            self.assertEqual(compare(self.t,self.s,[event])[0],status)
        self.assertIsNone(compare(self.t,self.s,[dict(self.e,content_hash=None)])[1]['digest'])

    def test_reject_wrong_or_late_inputs(self):
        with self.assertRaises(ValueError):compare(self.t,dict(self.s,digest='abc'),[self.e])
        with self.assertRaises(ValueError):compare(self.t,dict(self.s,page_id=101),[self.e])
        with self.assertRaises(ValueError):compare(self.t,self.s,[dict(self.e,rev=1001)])
        with self.assertRaises(ValueError):compare(self.t,self.s,[dict(self.e,ts='2025-02-01 00:00:00')])
        self.assertEqual(compare(self.t,dict(self.s,redirect=True),[self.e])[0],'stub_metadata_mismatch')

    def test_digest_origin(self):
        xml="""<page><id>1</id><title>Page</title><ns>0</ns><revision><id>2</id>
             <timestamp>2024-01-01T00:00:00Z</timestamp><model>wikitext</model>
             <text bytes="55" sha1="abcd"/>{}</revision></page>"""
        self.assertEqual(parse_page(ET.fromstring(xml.format('')))['digest_origin'],'text/@sha1')
        self.assertEqual(parse_page(ET.fromstring(xml.format('<sha1>abcd</sha1>')))['digest_origin'],'revision/sha1')
        with self.assertRaises(ValueError):parse_page(ET.fromstring(xml.format('<sha1>abc</sha1>')))
