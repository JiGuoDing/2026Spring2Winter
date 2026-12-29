import unittest
import itertools
from jan_download29 import cut,spans
from candidate_merge29 import assess
from jan_reconcile29 import audit

class TestSelection(unittest.TestCase):
    def test_optimal_ranges(self):
        for gaps in itertools.product((0,1,3,9),repeat=3):
            b=[[0,1,[10]]]
            for i,g in enumerate(gaps):
                a=b[-1][1]+g+1
                b.append([a,a+1,[11+i]])
            value=spans(b,penalty=3,cap=8)
            self.assertEqual(b,[x for r in value for x in r['blocks']])
            def options():
                for mark in itertools.product((0,1),repeat=3):
                    stops=[0]+[i+1 for i,v in enumerate(mark) if v]+[4]
                    counts=[b[j-1][1]-b[i][0]+1 for i,j in zip(stops,stops[1:])]
                    if max(counts)<=8:yield sum(counts)+3*len(counts)
            self.assertEqual(sum(r['end']-r['start']+4 for r in value),min(options()))
    def test_skip_holes_and_keep_tail(self):
        blocks=[[100,103,[19]],[106,109,[32]],[110,None,[48]]]
        merged,tail=spans(blocks)
        out,entries=cut(b'BZh0..BZh1',merged)
        self.assertEqual((out,[e['offset'] for e in entries]),(b'BZh0BZh1',[0,4]))
        self.assertEqual(cut(b'BZh2',tail)[1][0]['end'],113)
        with self.assertRaises(ValueError):cut(b'BZh0..XXh1',merged)
        with self.assertRaises(ValueError):cut(b'BZh0',merged)

class TestCandidate(unittest.TestCase):
    def setUp(self):
        self.x=dict(page_id=25,rev=99,parent=17,nbytes=1500,ts='2025-01-22 00:00:00',
                    digest='abc',quality='ok',kind='no_directive',ties=1)
        self.p=dict(page_id=25,rev=99,nbytes=1500,event_ts=self.x['ts'],event_parent=17,event_bytes=1500,
                    event_hash='abc',cohort='original')
    def test_events(self):
        self.assertEqual(assess(self.p,self.x),'text_checked')
        for k in ('event_hash','event_bytes','event_parent','event_ts'):
            self.assertEqual(assess({**self.p,k:None},self.x),'event_mismatch')
        self.assertEqual(assess(self.p,dict(self.x,ts='2025-02-01 00:00:00')),'invalid_time')
    def test_alternates(self):
        for changes,result in [
                (dict(rev=None),'no_opening_record'),(dict(ties=2),'time_tie'),(dict(rev=18),'different_revision'),
                (dict(nbytes=1),'length_mismatch'),(dict(quality='missing'),'missing_or_bad'),
                (dict(kind='qualified'),'redirect'),(dict(kind='uncertain'),'uncertain')]:
            self.assertEqual(assess(self.p,dict(self.x,**changes)),result)
    def test_prior_review(self):
        for cohort in ('reviewed','guard','restored'):
            p=dict(self.p,cohort=cohort,review_ts=self.x['ts'],review_parent=17,review_hash='abc',review_rev=99)
            self.assertEqual(assess(p,self.x),'text_checked')
            self.assertEqual(assess(dict(p,review_ts=None),self.x),'review_mismatch')
    def test_wrong_id(self):
        with self.assertRaises(ValueError):assess(self.p,dict(self.x,page_id=32))
    def test_snapshot_binding(self):
        t=dict(self.x,title_source='event',start=109,expected_digest='abc')
        r=dict(self.x,title_source='event',block=109,raw_sha256='a'*64,verified=True,reason='ok',event_digest_verified=True)
        self.assertEqual(audit(self.p,t,r),'text_checked')
        self.assertEqual(audit(self.p,t,dict(r,verified=False,reason='wrong_title')),'source_wrong_title')
        for changes in (dict(block=100),dict(rev=77),dict(parent=7),dict(event_digest_verified=False),
                        dict(reason='missing'),dict(verified=False),dict(title_source='roster')):
            with self.assertRaises(ValueError):audit(self.p,t,dict(r,**changes))
