import unittest
from missing_feb29 import trace,correlate,extract_log_item,START
class February(unittest.TestCase):
    ref=dict(page_id=8,rev=99,title='A',index=None,prior='no_index_entry',outside_ranges=False)
    deletion=dict(page_id=8,ts=START,ns=0,title='A',entity='page',action='delete')
    log=dict(ts=START,src='A',kind='delete',op='delete')
    stop='2025-02-03 14:54:35'
    def run_trace(self,e,l):
        return trace(self.ref,e,l,self.stop)['classification']
    def test_boundaries(self):
        for change in ({'page_id':9},{'ts':'2025-01-31 23:59:59'},{'ts':'2025-02-03 14:54:36'}):
            self.assertEqual(self.run_trace([dict(self.deletion,**change)],[self.log]),'not_explained')
        self.assertEqual(self.run_trace([self.deletion],[self.log]),'deletion_with_log')
    def test_bad_log(self):
        for change in ({'op':'revision'},{'src':'Draft:A'},{'ts':'2025-02-01 00:00:01'}):
            self.assertEqual(self.run_trace([self.deletion],[dict(self.log,**change)]),'deletion_event_only')
    def test_draft(self):
        e=dict(self.deletion,action='move',ns=118)
        row=dict(self.ref,prior='namespace_mismatch',index='Draft:A')
        m=dict(self.log,kind='move',op='move_redir',dst='Draft:A')
        self.assertEqual(trace(row,[e],[m],self.stop)['classification'],'moved_to_draft')
        self.assertEqual(trace(row,[e],[dict(m,src='B')],self.stop)['classification'],'not_explained')
    def test_target_bytes(self):
        raw='<logitem><id>67</id><type>move</type><action>move</action><logtitle>A</logtitle><params>"4::target";s:8:"Draft:é";</params></logitem>'.encode()
        self.assertEqual(extract_log_item(raw,'2025-02-01T00:00:00Z')['dst'],'Draft:é')
    def test_outside(self):
        self.assertEqual(trace(dict(self.ref,outside_ranges=True),[],[],self.stop)['classification'],'outside_range')
    def test_multiple_logs(self):
        self.assertEqual(self.run_trace([self.deletion],[self.log,self.log]),'deletion_event_only')
if __name__=='__main__':unittest.main()
