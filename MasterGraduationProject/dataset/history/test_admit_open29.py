import unittest
from admit_open29 import claims,role,traffic,screen
from pre_label29 import classify
from history_speed29 import measure,START
from datetime import timedelta
class Admission(unittest.TestCase):
    q=dict(page_id=5,jan_ordinary=True,dec_ordinary=True,jan_rev=4,jan_title='Q',jan_bytes=10,
        dec_rev=4,stable=True,opening_rev=4,ties=1,children=0,bridge_events=0,lifecycle_events=0,
        other_children=0,other_claims=0,title_collision=False,revision_collision=False)
    a=dict(page_id=5,rev=4,parent=3,ts='2025-01-07 23:00:00',nbytes=-1,digest=None,ties=1)
    x=dict(page_id=5,rev=4,parent=3,ts='2025-01-07 23:00:00',nbytes=10,jan_sha1='abc',title='Q',
        ns=0,chain='stable',metadata_match=True,conflicts=[],payload_match=None,
        revision_action_hits=[],dec_rev=4)
    def test_absence_is_not_disagreement(self):
        self.assertEqual(claims(self.q,self.x,self.a),'supported')
        self.assertEqual(claims(self.q,self.x,dict(self.a,nbytes=10,digest='abc')),'supported')
        self.assertEqual(claims(self.q,self.x,dict(self.a,nbytes=9)),'annual_contradiction')
        self.assertEqual(claims(self.q,self.x,dict(self.a,digest='different')),'annual_contradiction')
        self.assertEqual(claims(self.q,dict(self.x,payload_match=False),self.a),'contradiction')
    def test_neutral(self):
        for v in [None,0,10000000]:
            self.assertEqual(claims(dict(self.q,visits=v,in_fixed=True,quality='missing',cache_hit=True),self.x,self.a),'supported')
    def test_risks(self):
        for k in ('bridge_events','other_claims','children','title_collision','revision_collision','lifecycle_events'):
            self.assertEqual(claims(dict(self.q,**{k:1}),self.x,self.a),'event_branch')
        self.assertEqual(claims(self.q,dict(self.x,revision_action_hits=[4]),self.a),'visibility_review')
        self.assertEqual(claims(self.q,dict(self.x,revision_action_hits=[3]),self.a),'supported')
        self.assertEqual(claims(self.q,dict(self.x,ts='2025-02-01 00:00:00'),self.a),'time')
        self.assertEqual(claims(dict(self.q,ties=2),self.x,self.a),'event_branch')
        self.assertEqual(claims(self.q,dict(self.x,page_id=6),self.a),'identity')
        self.assertEqual(claims(self.q,dict(self.x,conflicts=['fork']),self.a),'contradiction')
    def test_roles(self):
        b=dict(self.a,nbytes=10,digest='abc',verified=True,raw_sha256='ok',kind='no_directive',quality='ok')
        self.assertEqual(role(self.x,b),'ordinary')
        self.assertEqual(role(self.x,dict(b,kind='direct')),'check_directive')
        self.assertEqual(role(self.x,None),'body_not_observed')
        self.assertEqual(role(self.x,dict(b,digest='changed')),'recheck')
    def test_heat(self):
        spec=dict(age_days=[1,7,30,90],bytes=[4096,65536],views=[1,60,600,6000])
        t=dict(page_id=5,conflicts='',same_basis=True,observed_days=60,finding='consistent',last_day=None,visits=0,same_title=0,
               absent_id=0,other_id=0,evidence='robust',heat_band=0)
        self.assertEqual(traffic(self.x,t,None,spec)['heat_input'],0)
        self.assertIsNone(traffic(self.x,dict(t,other_id=7,evidence='title_conflict',heat_band=None),None,spec)['heat_input'])
        with self.assertRaises(AssertionError):traffic(self.x,dict(t,observed_days=59),None,spec)
    def test_boundary(self):
        def row(j):return dict(time=(START+timedelta(seconds=j)).isoformat(),volume=j,targets=1,pages=2,revisions=3,
                                xml_bytes=4,compressed=5,host='gpu04',method='main')
        self.assertEqual(measure([row(-1),row(0),row(1)],START,START+timedelta(seconds=1))['amounts']['volumes'],1)
        with self.assertRaises(AssertionError):measure([row(0),row(0)],START,START+timedelta(seconds=1))
class PreLabel(unittest.TestCase):
    t=dict(page_id=7,rev=10,title='Main',ts='2025-01-30 01:00:00',parent=9,nbytes=10,expected_digest='z')
    e=dict(page_id=7,rev=10,title='Main',ts='2025-01-30 01:00:00',parent=9,nbytes=10,content_hash='z',ns=118,entity='revision',action='create')
    def test_move(self):
        move=dict(self.e,ns=0,rev=None,entity='page',action='move')
        log=dict(kind='move',associated=10,src='Draft:Main',dst='Main',at_utc=move['ts'],log_id=2)
        self.assertEqual(classify(self.t,'label',[self.e,move],[log]),('logged_move',2))
        for bad in [dict(log,associated=9),dict(log,src='Other'),dict(log,at_utc='2025-02-01 00:00:00')]:
            self.assertEqual(classify(self.t,'label',[self.e,move],[bad])[0],'hold')
        self.assertEqual(classify(self.t,'label',[self.e,move,dict(self.e,rev=11,parent=10)],[log])[0],'hold')
    def test_creation(self):
        e=dict(self.e,ns=0,parent=0);birth=dict(e,rev=None,created=e['ts'],entity='page')
        t=dict(self.t,parent=0)
        self.assertEqual(classify(t,'later_or_tied_action',[e,birth,dict(birth,action='create-page')],[])[0],'paired_creation')
        self.assertEqual(classify(t,'later_or_tied_action',[e,birth],[])[0],'hold')
if __name__=='__main__':unittest.main()
