import unittest
from history_reuse29 import ahead,comparable
class Checks(unittest.TestCase):
    c=dict(active={'gpu04':30},proofs={'31':'v'},errors={})
    def test_later_only(self):
        self.assertTrue(ahead(self.c,dict(host='gpu04',seq=32)))
        for seq in [29,30,31]:
            self.assertFalse(ahead(self.c,dict(host='gpu04',seq=seq)))
        self.assertFalse(ahead(self.c,dict(host='gpu05',seq=32)))
        self.assertFalse(ahead(dict(self.c,errors={'gpu04':'stop'}),dict(host='gpu04',seq=32)))
    def test_must_replay(self):
        a=dict(attempts={'31':dict(proof='v',state='kept_separate')})
        self.assertEqual(comparable(self.c,a),[31])
        with self.assertRaises(AssertionError):comparable(dict(self.c,proofs={'31':'w'}),a)
if __name__=='__main__':unittest.main()
