"""Offline reconciliation of the new reservations. No downloads, network or publication."""
from collections import Counter
import unittest
from unittest.mock import patch

import placement2484 as placement
import route_after1908 as route
from base import inventory,sha


class RoutesAfter1908(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review,cls.pins,cls.independent,cls.overlap = route.prior_inputs()
        cls.route,cls.tail = route.load(route.ROUTES),route.load(route.TAIL)
        cls.plan = route.load(placement.PLAN)

    def test_universe_and_official_metadata(self):
        self.assertEqual((len(self.independent),len(self.overlap),len(self.pins)),(1225,58,20))
        self.assertEqual(self.pins,self.route['reservation_sha256'])
        self.assertEqual(sha(route.TAIL),self.route['tail_sha256'])
        self.assertEqual(self.route['frame'],self.review['combined_sha256'])
        self.assertEqual(self.route['queue'],self.review['todo_sha256'])
        self.assertFalse(self.route['draw_allowed'] or self.route['membership_changed'] or self.route['uses_activity'])
        self.assertEqual(self.tail['excluded_overlap'],self.overlap)
        self.assertFalse(self.tail['reserved'])
        combined = self.route['selected']+self.tail['independent']
        self.assertEqual(Counter(x['file'] for x in combined),Counter(x['file'] for x in self.independent))
        official = {x['file']:x for x in inventory() if x.get('kind')=='text'}
        for x in combined:
            y = official[x['file']]
            self.assertEqual((x['size'],x['sha256']),(int(y['bytes']),y['official_sha256']))

    def test_replay_and_unmatched_files(self):
        combined = self.route['selected']+self.tail['independent']
        evidence = {x['file']:(x['pending'],x['review']) for x in combined}
        counts = [(i,*evidence[x['file']]) for i,x in enumerate(self.independent)
                  if any(evidence[x['file']])]
        matched = route.totals(combined)
        self.assertEqual((matched['pending'],matched['review']),(1112558,0))
        counts.append((-1,self.review['bodies']['not_covered']-matched['pending'],
                       self.review['all_queues']-matched['review']))
        with patch.object(route,'count_needs',return_value=counts):
            planned,tail = route.plan()
        self.assertEqual(dict(planned,tail_sha256=sha(route.TAIL)),self.route)
        self.assertEqual(tail,self.tail)
        self.assertEqual(self.tail['zero_intersection_files'],
            [x['file'] for x in self.independent if evidence[x['file']]==(0,0)])
        self.assertEqual(len(self.tail['zero_intersection_files']),2)
        self.assertEqual(len(self.tail['independent']),649)
        for off in range(0,576,24):
            batch = self.route['selected'][off:off+24]
            self.assertEqual(Counter(x['reason'] for x in batch),{'pending':12,'review':8,'grid':4})
            self.assertTrue(all(x['pending']>0 for x in batch))

    def test_invalid_need_counts(self):
        review = dict(bodies=dict(not_covered=2),all_queues=1)
        for counts in ([(0,2,0)],[(0,1,0),(0,1,1)],[(1,2,1)],[(-2,2,1)]):
            with self.assertRaises(AssertionError):
                route.classify(review,[{}],counts)
        with self.assertRaises(ValueError):
            route.select([dict(file='ignored',pending=0,review=0)])

    def test_dual_host_and_pending(self):
        self.assertEqual(placement.reservations(),self.plan)
        self.assertEqual(sha(placement.PLAN),'955c427c16dc12a6abe30cea0f35f6223931ad32b44f7ce218f91577e26b2aaf')
        stored = route.load(placement.SCAN)['prior_receipt_sha256']
        self.assertEqual(set(stored)|set(self.plan['pending_jobs']),{f'p{i}' for i in range(1429,1909)})
        self.assertTrue(set(stored).isdisjoint(self.plan['pending_jobs']))
        self.assertEqual(self.plan['source_bytes'],dict(gpu04=7618523627,gpu05=26287700570))
        for start in range(1909,2485,24):
            hosts = Counter()
            for i in range(start,start+24):
                x = self.plan['jobs'][f'p{i}']
                y = self.route['selected'][i-1909]
                self.assertEqual((x['file'],x['bytes'],x['sha256']),(y['file'],y['size'],y['sha256']))
                hosts[x['host']]+=1
            self.assertEqual(hosts,{'gpu04':8,'gpu05':16})


if __name__ == '__main__':
    unittest.main()
