import unittest
from tail_stage import plan
from tail_review import targets,groups,classify,build_report

class Review(unittest.TestCase):
    def test_no_fallback(self):
        row=dict(rev=10,status='ok',digest='aa',kind='no_directive')
        self.assertEqual(classify(10,[]),'absent')
        self.assertEqual(classify(10,[row,row]),'time_tie')
        self.assertEqual(classify(11,[row]),'different_revision')
        self.assertEqual(classify(10,[dict(row,status='missing')]),'unreadable')
        self.assertEqual(classify(10,[dict(row,kind='direct')]),'redirect')
        self.assertEqual(classify(10,[dict(row,kind='uncertain')]),'uncertain_directive')

    def test_group_partition(self):
        items=plan()
        joins=list(groups(items))
        selected,held=targets()
        self.assertEqual((len(selected),len(held)),(195312,3869))
        self.assertEqual(sum(p in selected for p,h,j in joins),3)
        self.assertEqual(len({j for p,h,js in joins for j in js[1:]}),256)
        self.assertEqual([js[0] for p,h,js in joins if p==4848272],['p06'])
        self.assertEqual(selected[4848272],1273142803)

    def test_not_promoted(self):
        r=build_report({},dict(),{},dict())
        self.assertFalse(r['finished'] or r['integrated'] or r['draw_allowed'])
