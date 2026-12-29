"""Offline checks for uncertain syntax and the non-selecting roster comparison."""
import unittest
from uncertain_identity29 import syntax,compare

class Syntax(unittest.TestCase):
    def test_link_punctuation(self):
        for name,expect in [('A&B','literal_ampersand'),('A &amp; B','possible_entity'),
                            ('A&#32;B','possible_entity'),('A%20B','possible_percent_escape'),
                            ('99%','literal_percent'),('Topic|Visible name','piped_link')]:
            self.assertEqual(syntax('#REDIRECT [['+name+']]')['reason'],expect)

    def test_comment_and_space(self):
        self.assertEqual(syntax('\ufeff<!-- hidden -->\n#REDIRECT [[A]]')['reason'],'leading_comment')
        self.assertEqual(syntax('# REDIRECT [[A]]')['reason'],'space_after_hash')
        self.assertEqual(syntax('#REDIRECT User')['reason'],'no_immediate_complete_link')

    def test_no_text_leak(self):
        flags=syntax('#redirect [[Secret&Object]]\n{{Secret template}}')
        self.assertEqual(set(flags),{'reason','flags'})
        self.assertNotIn('Secret',str(flags))
        self.assertIn('template_after',flags['flags'])

    def test_plain_not_uncertain(self):
        for text in ('#REDIRECT [[A]]','Plain article'):
            with self.assertRaises(AssertionError):syntax(text)

    def test_diagnostic_only(self):
        a=dict(page_id=2,rev=5,nbytes=4)
        b=dict(a,ns=118,is_redirect=True)
        self.assertEqual(compare(a,b),'same_version_redirect_ns_118')
        self.assertEqual(compare(a,dict(b,rev=6)),'different_revision')
        self.assertEqual(compare(a,dict(b,nbytes=3)),'different_length')
        self.assertEqual(compare(a,None),'absent')
        with self.assertRaises(ValueError):compare(a,dict(b,page_id=9))

if __name__=='__main__':unittest.main()
