import unittest
from frame_proposal29 import bucket_role,trial,origin
from sample_design import quotas
class Review(unittest.TestCase):
    def test_dated(self):
        for label in ('logged_move','paired_creation','unique_terminal'):
            self.assertEqual(bucket_role(label,'direct'),'redirect_version')
            self.assertEqual(bucket_role(label,'no_directive'),'ordinary_version')
            self.assertEqual(bucket_role(label,'unsupported'),'directive_review')
        self.assertEqual(bucket_role('unknown','no_directive'),'name_review')
    def test_old_roles_kept(self):
        a=origin()
        self.assertEqual(len(a['admit_open29']),1625)
        self.assertEqual(len(a['prior']),236)
        self.assertEqual(len(a['conflict_body29']),28)
        self.assertEqual(len(a['missing_follow29']),132)
        self.assertFalse(a['conflict_body29'].keys()&a['missing_follow29'].keys())
    def test_toy_quota(self):
        ks=[(a,b,c) for a in range(5) for b in range(3) for c in [-1,1,2,3,4]]
        pop={k:90000 for k in ks};pop[ks[0]]+=6945523-75*90000-1
        q=quotas(pop,1000000)
        stage=dict(strata=[dict(key=k,population=pop[k],quota=q[k]) for k in ks],roles={'redirect_evidence':1})
        rows=[dict(cell=ks[2],proposal='redirect_version',strict='exact_redirect'),
              dict(cell=ks[2],proposal='redirect_version',strict='snapshot_label_differs'),
              dict(cell=ks[1],proposal='body_verified_owner_disputed',strict='prior_conflict')]
        baseline=dict(cells=[dict(recency='01_le1',size_bin=1,heat=1,ordinary_with_event_difference=265)])
        t=trial(rows,[dict(cell=ks[0])],stage,baseline)
        self.assertEqual(t['quota'],1000000)
        self.assertEqual(t['conditional_population'],6945522)
        self.assertEqual(t['unresolved_or_prior_flags'],266)
if __name__=='__main__':unittest.main()
