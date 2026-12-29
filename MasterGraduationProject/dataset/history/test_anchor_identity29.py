import unittest
import anchor_identity29 as audit

class TestTransitions(unittest.TestCase):
    def point(self,rev,parent,owner=8,ts='2025-01-30 10:00:00',**extra):
        values=dict(rev=rev,parent=parent,page_id=owner,ts=ts,entity='revision',action='create',ns=0,title='A',
                    digest='xx',nbytes=12,source_month=ts[:7],source_row=rev)
        values.update(extra)
        return values

    def walk(self,*events):
        return audit.trace(4,None,audit.group(events,'parent'),8,'2025-01-22',audit.CUT)

    def test_parent_before_child_in_same_second(self):
        key,trail=self.walk(self.point(12,10),self.point(9,12),self.point(10,4))
        self.assertEqual(key,'same_id_path')
        self.assertEqual([row['rev'] for row in trail],[10,12,9])

    def test_no_cross_page_promotions(self):
        self.assertEqual(self.walk(self.point(6,4,owner=18))[0],'foreign_owner')

    def test_non_unique_chain(self):
        self.assertEqual(self.walk(self.point(6,4),self.point(5,4))[0],'branch')
        self.assertEqual(self.walk(self.point(5,4),self.point(4,5))[0],'cycle')
        self.assertEqual(audit.trace(4,9,{},8,audit.START,audit.CUT)[0],'disconnected')

    def test_time_guard(self):
        for ts in ['2025-02-01 00:00:00','2025-01-21 23:59:59']:
            self.assertEqual(self.walk(self.point(6,4,ts=ts))[0],'time_conflict')

    def test_movement(self):
        x=self.point(6,4,ns=118,title='A',entity='page',action='move')
        log=dict(kind='move',src='A',dst='Draft:A',at_utc=x['ts'],log_id=1)
        anchor=dict(ns=0,title='A')
        self.assertEqual(audit.reconstruct([x],anchor,[log]),('linked_move',[1]))
        for g in [[],[dict(log,dst='Other')],[dict(log,src='B')],[log,log]]:
            self.assertEqual(audit.reconstruct([x],anchor,g)[0],'move_not_linked')
        self.assertEqual(audit.reconstruct([x,x],anchor,[log])[0],'ambiguous_same_second')
        self.assertEqual(audit.reconstruct([dict(x,action='merge')],anchor,[log])[0],'complex_lifecycle')

    def test_no_assumed_payload(self):
        e=self.point(5,4)
        x=dict(e,kind='no_directive',quality='ok',ties=1)
        self.assertEqual(audit.source_check(x,e),'ordinary_text')
        self.assertEqual(audit.source_check(dict(x,kind='uncertain'),e),'uncertain_directive')
        self.assertEqual(audit.source_check(dict(x,kind='qualified'),e),'redirect_directive')
        self.assertEqual(audit.source_check(dict(x,quality='missing'),e),'body_unavailable')
        self.assertEqual(audit.source_check(dict(x,ties=2),e),'tied_revisions')
        self.assertEqual(audit.source_check(dict(x,digest='z'),e),'payload_differs')
        self.assertEqual(audit.source_check(dict(x,page_id=12),e),'metadata_differs')
        self.assertEqual(audit.source_check(x,dict(e,nbytes=None)),'event_fields_missing')

    def test_redirect_only_for_same_version(self):
        e=self.point(5,4)
        a=dict(rev=4,page_id=8,title='A',ns=0)
        x=dict(e,kind='uncertain',quality='ok',ties=1)
        p=dict(revision_collision=False,title_collision=False)
        stub=dict(e,wiki=True,redirect=True)
        for rev in [4,5]:
            result=audit.later(p,a,x,dict(stub,rev=rev),{4:[e]},[e],[],[])
            self.assertEqual(result['terminal_stub_check']=='redirect_at_same_revision',rev==5)
            self.assertEqual(result['annual_comparison'],'uncertain_directive')

    def test_hidden_title_does_not_prove_move(self):
        a=dict(ns=118,title=None)
        event=self.point(5,4,action='move',entity='page')
        self.assertEqual(audit.reconstruct([event],a,[])[0],'anchor_title_absent')

    def test_later_name_ambiguity(self):
        e=self.point(5,4)
        a=dict(rev=4,page_id=8,title='A',ns=0)
        x=dict(e,kind='no_directive',quality='ok',ties=1)
        p=dict(revision_collision=False,title_collision=False)
        for title,expected in [('A','linked_ordinary_text'),('B','head_name_differs')]:
            row=dict(e,title=title)
            self.assertEqual(audit.later(p,a,x,None,{4:[row]},[row],[],[])['review'],expected)
        self.assertEqual(audit.later(p,a,x,None,{4:[e]},[e],[],[{}])['review'],'title_competition')

if __name__=='__main__':unittest.main()
