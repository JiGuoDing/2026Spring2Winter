from history_ahead29 import opportunities
import unittest
class TestPrioritization(unittest.TestCase):
    jobs=[dict(host='gpu04' if n%2 else 'gpu05',seq=n) for n in range(1,13)]
    def eligible(self,active=3,signed=11,existing=(),occupied=(),errors=None):
        state=dict(active={'gpu04':active} if active else {},errors=errors,proofs={'1':'test'})
        return opportunities(self.jobs,'gpu04',set(str(i) for i in range(1,signed+1)),state,set(occupied),set(existing))
    def test_separate(self):
        self.assertEqual(self.eligible(),[7,9,11])
        self.assertEqual(self.eligible(occupied=[9],existing=[7]),[11])
        self.assertEqual(self.eligible(existing=[5,7,9]),[])
        self.assertEqual(self.eligible(signed=6),[])
    def test_moving_frontier(self):
        self.assertEqual(self.eligible(active=5),[9,11])
        self.assertEqual(self.eligible(active=7),[11])
        self.assertEqual(self.eligible(active=9),[])
        self.assertEqual(self.eligible(active=None),[])
        self.assertEqual(self.eligible(errors={'gpu05':'stop'}),[])
if __name__=='__main__':unittest.main()
