import unittest
from absent_identity29 import traced,xml_match,birth,coincidence,analyze,JAN_FOOTER

def event(tag='rev',pid=1,ts='2025-01-26 04:18:25',name='A',ns=0,rev=9,parent=0):
    return dict(page_id=pid,title=name,ns=ns,ts=ts,entity='revision' if tag=='rev' else 'page',
                 rev=rev if tag=='rev' else None,parent=parent if tag=='rev' else None,
                 action='create' if tag=='rev' else tag,nbytes=33,content_hash='a')
def annual(**changes):
    x=dict(page_id=1,title='A',rev=9,parent=0,quality='ok',kind='no_directive',nbytes=33,digest='0a',
           ties=1,ts='2025-01-26 04:18:25')
    x.update(changes)
    return x

class AbsentTests(unittest.TestCase):
    def test_chain(self):
        a=event();b=event(rev=3,parent=9)
        result=traced([b,a])
        self.assertEqual(result,('single_root_chain',[a,b]))
        self.assertEqual(traced([b])[0],'no_root_in_window')
        self.assertEqual(traced([a,b,event(rev=4,parent=9)])[0],'branching')
        self.assertEqual(traced([a,a])[0],'duplicate')
        self.assertEqual(traced([a,event(rev=4,parent=5)])[0],'detached')
        self.assertEqual(traced([a,event(rev=4,parent=9,ts='2025-01-24')])[0],'clock')

    def test_metadata(self):
        e=[event()]
        self.assertEqual(xml_match(annual(),e),'matching_revision')
        self.assertEqual(xml_match(annual(page_id=4),e),'metadata_conflict')
        self.assertEqual(xml_match(annual(digest='abc'),e),'metadata_conflict')
        self.assertEqual(xml_match(annual(nbytes=7),e),'metadata_conflict')
        self.assertEqual(xml_match(annual(ties=2),e),'annual_tie')
        self.assertEqual(xml_match(annual(),e+[event(rev=2,parent=9,ts='2025-01-31')]),'later_revision_observed')

    def test_ambiguous_first(self):
        self.assertEqual(birth([event('create')],[event()]),'no_unique_creation_pair')
        self.assertEqual(birth([event('create'),event('create-page',ns=118)],[event()]),'creation_name_differs')
        es=[event('create',ts=JAN_FOOTER),event('create-page',ts=JAN_FOOTER)]
        self.assertEqual(birth(es,[event(ts=JAN_FOOTER)]),'paired_at_or_before_footer')
        self.assertEqual(birth(es,[event()]),'creation_time_differs')

    def test_coincidences_need_own_witness(self):
        a=event('create');other=event('delete',pid=2)
        log=dict(at_utc=a['ts'],src='A',kind='delete',op='delete')
        self.assertEqual(coincidence([a],[other],[log]),'other_id_deletion_and_log')
        self.assertEqual(coincidence([a],[other],[]),'no_clear_pair')
        self.assertEqual(coincidence([a],[event('delete')],[log]),'no_clear_pair')
        self.assertEqual(coincidence([a],[event('delete',pid=2,ns=118)],[log]),'no_clear_pair')
        self.assertEqual(coincidence([a],[],[dict(log,kind='move',no_redirect=1)]),'move_leaving_no_redirect')
        self.assertEqual(coincidence([a],[],[dict(log,kind='move',no_redirect=0)]),'move_without_suppression_flag')
        self.assertEqual(coincidence([a],[],[dict(log,kind='move',no_redirect=None)]),'no_clear_pair')

    def test_origin_never_bypasses_rivals(self):
        own=[event('create'),event('create-page'),event()]
        src=dict(events=own,logs=[],rosters={'jan23':[]})
        by={1:dict(dec_rev=None,opening_rev=9,in_fixed=True,observed_events=3,quality='ok',kind='no_directive',ties=1)}
        self.assertTrue(analyze(src,by,{1:annual()})[0]['concordant_creation_and_head'])
        for other in [event(pid=5),event(name='B',pid=6,rev=2,parent=9)]:
            self.assertFalse(analyze(dict(src,events=own+[other]),by,{1:annual()})[0]['concordant_creation_and_head'])
        self.assertFalse(analyze(dict(src,rosters={'jan23':[event(pid=5,name='B')]}),by,{1:annual()})[0]['concordant_creation_and_head'])
        with self.assertRaises(AssertionError):
            analyze(dict(src,events=own+[event(pid=5,ts='2025-02-01')]),by,{1:annual()})
if __name__=='__main__':unittest.main()
