import unittest
from identity_move29 import link
class TestLink(unittest.TestCase):
    def test_destinations(self):
        ts='2025-02-01 03:03:45'
        e=dict(page_id=8,ts=ts,entity='page',action='move',ns=118,title='B')
        m=dict(kind='move',ts=ts,src='A',dst='Draft:B')
        x=dict(page_id=8,title='A',move_steps=[dict(event=e,matched=[m])])
        r=dict(observed_title='Draft:B',observed_ns=118)
        self.assertEqual(link(x,r),'corroborated_later_move')
        self.assertEqual(link(x,dict(r,observed_ns=0)),'different_destination')
        self.assertEqual(link(dict(x,page_id=7),r),'other_event')
        self.assertEqual(link(dict(x,title='B'),r),'log_mismatch')
        self.assertEqual(link(dict(x,move_steps=x['move_steps']*2),r),'time_uncertain')
        self.assertEqual(link(dict(x,move_steps=[]),r),'no_move')
if __name__=='__main__':unittest.main()
