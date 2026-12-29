import unittest
from jan_event_details29 import partial,explain,BOUNDARY


class SameOwnerTest(unittest.TestCase):
    def setUp(self):
        self.e=dict(page_id=11,rev=24,ts='2025-01-29 10:05:54',parent=12,
                    nbytes=None,content_hash=None,title='Old name',ns=0)
        self.t=dict(page_id='11',rev='24',jan_parent='12',jan_ts=self.e['ts'],title_check='matched')
        self.m=dict(page_id=11,action='move',ts='2025-01-29 10:05:55',ns=0,title='New name')
        self.log=dict(associated=24,at_utc=self.m['ts'],kind='move',src='Old_name',dst='New_name')

    def test_revision_bound_log(self):
        self.assertEqual(explain(11,self.e,'New_name',[self.m],[self.log])[0],'later_move_and_exact_revision_log')
        for change in [dict(associated=23),dict(at_utc=BOUNDARY),dict(kind='delete')]:
            tag,_,proof=explain(11,self.e,'New_name',[self.m],[dict(self.log,**change)])
            self.assertEqual((tag,proof),('later_move_matches_page_and_destination',[]))

    def test_identity_requires_more_than_title(self):
        for change in [dict(page_id=12),dict(ts=BOUNDARY),dict(ns=2),dict(title='New'),dict(action='create')]:
            self.assertEqual(explain(11,self.e,'New_name',[dict(self.m,**change)],[self.log])[0],
                             'no_local_move_witness')

    def test_time_and_ambiguity(self):
        for time in [self.e['ts'],'2025-01-29 10:05:52']:
            self.assertEqual(explain(11,self.e,'New_name',[dict(self.m,ts=time)],[])[0],'same_second_or_earlier_move')
        self.assertEqual(explain(11,self.e,'New_name',[self.m,self.m],[])[0],'ambiguous_nearby_actions')
        self.assertEqual(explain(11,self.e,'New_name',[self.m],[dict(self.log,src='Other')])[0],
                         'log_needs_review')

    def test_absent_digest_never_created(self):
        self.assertEqual(partial(self.e,'Old_name',self.t,'abc'),'event_lacks_length_and_digest')
        for change in [dict(rev=22),dict(ns=1),dict(parent=4),dict(title='Old'),dict(content_hash='abc')]:
            self.assertEqual(partial(dict(self.e,**change),'Old_name',self.t,'abc'),'incomplete_other')
        self.assertEqual(partial(self.e,'Old_name',self.t,None),'incomplete_other')

if __name__=='__main__':unittest.main()
