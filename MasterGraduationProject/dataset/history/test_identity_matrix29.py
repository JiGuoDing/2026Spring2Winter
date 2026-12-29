import unittest
from identity_matrix29 import join,GROUPS

class Join(unittest.TestCase):
    def setUp(self):
        self.base=[dict(page_id=n,jan_rev=n,opening_rev=n,in_fixed=False,next_check=sorted(GROUPS[k])[0])
                   for n,k in enumerate(GROUPS,1)]
        self.rows={k:([dict(page_id=n,rev=n,classification='x')],'classification') for n,k in enumerate(GROUPS,1)}
    def test_identity(self):self.assertEqual(len(join(self.base,self.rows)),5)
    def test_no_substitution(self):
        self.rows['absent'][0].clear()
        with self.assertRaises(AssertionError):join(self.base,self.rows)
    def test_no_duplicates(self):
        self.rows['replay'][0].extend(self.rows['stable'][0])
        with self.assertRaises(AssertionError):join(self.base,self.rows)
    def test_no_wrong_revision(self):
        self.rows['stable'][0][0]['rev']=100
        with self.assertRaises(AssertionError):join(self.base,self.rows)
if __name__=='__main__':unittest.main()
