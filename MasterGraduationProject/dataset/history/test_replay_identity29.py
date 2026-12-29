"""Focused tests of same-ID path, name disagreement and conservative title diagnostics."""
from unittest import TestCase,main
from replay_identity29 import (topology,anchor_event,compare_xml,corroborate_stub,foreign_claims,
        movements,forms,echo,roster_check)

P=dict(page_id=42,jan_rev=13,jan_title='R',jan_bytes=100,dec_rev=12,stable=False)
def rev(number,parent,ts='2025-01-30 00:00:00',**kw):
    return dict(dict(entity='revision',action='create',page_id=42,rev=number,parent=parent,ts=ts,
                     nbytes=100,digest='ab',title='S',ns=0,source_row=number,source_month=ts[:7]),**kw)

class Replay(TestCase):
    def test_label_conflict_does_not_make_chain(self):
        e=rev(13,12,'2025-01-02 04:12:02')
        self.assertEqual(anchor_event(P,[e]),'same_revision_label_conflict')
        self.assertEqual(anchor_event(P,[dict(e,page_id=34)]),'different_page_id')
        self.assertEqual(topology(42,13,[e])[0],'no_seen_child')

    def test_same_second_follows_parent(self):
        a=rev(55,13);b=rev(42,55)
        self.assertEqual(topology(42,13,[b,a]),('single_path',[a,b]))
        self.assertEqual(topology(42,13,[b,rev(55,42)])[0],'disconnected')

    def test_future_and_clock(self):
        for stamp in ('2025-02-01','2024-11-30'):
            self.assertEqual(topology(42,13,[rev(15,13,stamp)])[0],'invalid_record')
        self.assertEqual(topology(42,13,[rev(13,12)])[0],'anchor_or_ancestor_clock')
        self.assertEqual(topology(42,13,[rev(15,13,'2025-01-01')])[0],'successor_clock')

    def test_ambiguous_parent(self):
        a=rev(15,13,'2025-01-22 10:00:00')
        for r,want in [(rev(16,13),'multiple_children'),(rev(15,16),'duplicate_revision'),
                       (rev(13,15,'2025-01-22 10:00:00'),'cycle'),(rev(16,5),'disconnected')]:
            self.assertEqual(topology(42,13,[a,r])[0],want)

    def test_other_page(self):
        r=rev(13,12,page_id=99);b=rev(15,13,page_id=99)
        reason,events=foreign_claims(42,13,[],{13:[r,b]})
        self.assertEqual(set(reason),{'different_anchor_owner','different_anchor_child'})
        self.assertEqual(len(events),2)
        self.assertEqual(topology(42,13,[b])[0],'invalid_record')

    def test_xml(self):
        v=rev(15,13);a=dict(v,quality='ok',kind='no_directive',ties=1)
        self.assertEqual(compare_xml(P,a,'single_path',[v]),'chain_head_and_digest')
        for change,want in [({'rev':16},'different_revision'),({'parent':0},'metadata_conflict'),
                            ({'ties':2},'same_second_hold'),({'kind':'direct'},'directive_or_uncertain')]:
            self.assertEqual(compare_xml(P,dict(a,**change),'single_path',[v]),want)

    def test_stub_position(self):
        v=rev(15,13);s=dict(v,redirect=False,wiki=True);idx={'title':'R'}
        self.assertEqual(corroborate_stub(P,s,idx,[v],[v]),'on_successor_path_metadata')
        self.assertEqual(corroborate_stub(P,s,{},[v],[v]),'missing_index')
        self.assertEqual(corroborate_stub(P,dict(s,nbytes=1),idx,[v],[v]),'event_length_conflict')

    def test_move_link(self):
        v=rev(15,13);e=dict(v,entity='page',action='move',rev=None)
        log=dict(kind='move',dst='S',src='R',associated=15,at_utc=e['ts'])
        self.assertEqual(movements([e,v],[log])[0]['result'],'log_revision')
        self.assertEqual(movements([e],[log])[0]['result'],'destination_time')
        self.assertEqual(movements([e,v],[dict(log,dst='Q')])[0]['result'],'no_unique_log')

    def test_url_handling(self):
        self.assertEqual(forms('A+B%20C'),{'A+B%20C','A+B_C'})
        self.assertEqual(forms('X%2520Y'),{'X%2520Y','X%20Y'})
        self.assertEqual(forms('X%FF'),{'X%FF'})

    def test_name_evidence(self):
        d='20250126'
        e=echo(P,[rev(15,13)],{42:[(d,'%52'),(d,'S')]},{'R':[(d,88),(d,None)]})
        self.assertEqual((e['category'],e['roster_url_days']),('other_event_only',[d]))
        self.assertEqual(e['other_claims'],[(d,'R',88)])
        self.assertEqual(e['no_id_claims'],[(d,'R')])

    def test_earlier_roster(self):
        v=dict(page_id=42,rev=13,ns=0,title='R',is_redirect=False,is_wikitext=True,nbytes=100)
        self.assertEqual(roster_check(P,dict(v,rev=12),v),'same_label')
        with self.assertRaises(ValueError):roster_check(P,dict(v,rev=12),dict(v,title='X'))

if __name__=='__main__':main()
