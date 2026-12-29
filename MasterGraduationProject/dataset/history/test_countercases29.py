import unittest
import countercases29 as c

class StructuralChecks(unittest.TestCase):
    def setUp(self):
        self.q=dict(page_id=1,jan_rev=9,dec_rev=8,jan_title='A',jan_ordinary=True,
                    observed_events=2,opening_rev=9,ties=1,**dict.fromkeys(c.FLAGS,0))
        self.a=dict(page_id=1,rev=8,parent=7,ts='2024-12-02 08:00:00',entity='revision',action='create',ns=0,title='A')
        self.b=dict(self.a,rev=9,parent=8,ts='2025-01-02 08:00:00')
    def test_coverage_independent(self):
        for quality in ('missing','ok','inconsistent'):
            for heat in (None,0,1,4):
                self.assertEqual(c.screen(dict(self.q,quality=quality,heat=heat,readable=False,
                    in_fixed=True,assessment='hold',jan_bytes=777,free_text='absent')),'unique_same_head')
    def test_not_quiet(self):
        for flag in c.FLAGS:self.assertEqual(c.screen(dict(self.q,**{flag:1})),'replay_required')
        self.assertEqual(c.screen(dict(self.q,jan_ordinary=False)),'no_ordinary_january_anchor')
    def test_annual_version_separate(self):
        self.assertEqual(c.screen(dict(self.q,opening_rev=None)),'no_annual_head')
        self.assertEqual(c.screen(dict(self.q,ties=2)),'same_second_revisions')
        self.assertEqual(c.screen(dict(self.q,opening_rev=10)),'head_differs')
    def test_export_overlap(self):
        self.assertEqual(c.check_path(self.q,[self.a,self.b]),1)
        self.assertEqual(c.check_path(self.q,[self.b,self.a]),1)
        with self.assertRaises(AssertionError):c.check_path(self.q,[dict(self.a,ts='2024-12-03 16:12:46'),self.b])
    def test_change_or_branch(self):
        for change in (dict(title='B'),dict(parent=7),dict(ns=1),dict(page_id=2),dict(ts='2025-02-01 00:00:00')):
            with self.assertRaises(AssertionError):c.check_path(self.q,[self.a,dict(self.b,**change)])
        with self.assertRaises(AssertionError):c.check_path(self.q,[self.a,self.b,dict(self.b,rev=12)])

if __name__=='__main__':unittest.main()
