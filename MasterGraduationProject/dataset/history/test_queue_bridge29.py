import unittest
from queue_bridge29 import chain,match

class Chain(unittest.TestCase):
    page=dict(page_id=7,jan_rev=10,jan_title='X')
    def e(self,r,p,t='2025-01-31 10:00:10',**kw):
        return dict(dict(page_id=7,rev=r,parent=p,entity='revision',action='create',ts=t,ns=0,title='X',
                         nbytes=10,digest='xyz'),**kw)

    def test_out_of_order_tie(self):
        tag,path=chain(self.page,[self.e(8,11),self.e(11,10)],[],[])
        self.assertEqual((tag,[e['rev'] for e in path]),('unique_chain',[11,8]))

    def test_earlier_anchor_and_child(self):
        events=[self.e(11,10),self.e(10,9,'2025-01-02'),self.e(9,5,'2024-12-02')]
        self.assertEqual(chain(self.page,events,[],[])[0],'unique_chain')
        self.assertEqual(chain(self.page,events[1:],[],[])[0],'no_observed_successor')

    def test_cycle_and_branches(self):
        for events,tag in [([self.e(11,10),self.e(10,11)],'cycle'),
                           ([self.e(11,10),self.e(12,10)],'branching'),
                           ([self.e(12,11),self.e(11,10),self.e(20,3)],'unconnected'),
                           ([self.e(11,10),self.e(11,10)],'duplicate_revision')]:
            self.assertEqual(chain(self.page,events,[],[])[0],tag)

    def test_clock(self):
        for t in ('2025-02-01','2024-12-02','2025-01-31 09:59:56'):
            self.assertEqual(chain(self.page,[self.e(11,10),self.e(12,11,t)],[],[])[0],'time_conflict')

    def test_name_and_id(self):
        self.assertEqual(chain(self.page,[],[1],[])[0],'foreign_revision_or_child')
        self.assertEqual(chain(self.page,[],[],[1])[0],'competing_title')
        self.assertEqual(chain(self.page,[self.e(11,10,ns=118)],[],[])[0],'title_or_namespace')
        self.assertEqual(chain(self.page,[self.e(11,10,entity='page')],[],[])[0],'lifecycle_or_action')

    def test_head(self):
        e=self.e(11,10);x=dict(e,ties=1,quality='ok',kind='no_directive')
        self.assertEqual(match(e,x),'matching_ordinary_head')
        for field,value,want in [('kind','direct','directive_direct'),('ties',2,'xml_time_tie'),
                  ('page_id',8,'metadata_differs'),('nbytes',12,'metadata_differs'),('rev',12,'other_revision'),
                  ('digest',None,'no_xml_body')]:
            self.assertEqual(match(e,dict(x,**{field:value})),want)
        self.assertEqual(match(dict(e,digest=None),x),'event_incomplete')

if __name__=='__main__':unittest.main()
