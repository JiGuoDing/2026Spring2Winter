"""Offline evidence replay and two-host placement checks for the 26 new batches."""
from collections import Counter
import unittest
from unittest.mock import patch
import route_after2484 as route
import placement3108 as alloc
from base import sha


class RoutesAfter2484(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review,cls.intervals=route.prior_inputs()
        cls.plan=route.load(route.ROUTES)
        cls.rest=route.load(route.TAIL)
        cls.hosts=route.load(alloc.PLAN)

    def test_inventory_disjoint(self):
        self.assertEqual((self.plan['baseline'],self.plan['reserved_through'],self.plan['first'],
                          self.plan['last'],self.plan['reservation_sha256']),(2484,2484,2485,3108,[]))
        self.assertFalse(self.plan['draw_allowed'] or self.plan['membership_changed'] or self.plan['uses_activity'])
        self.assertFalse(self.rest['reserved'])
        self.assertEqual(self.plan['frame'],self.review['combined_sha256'])
        self.assertEqual(self.plan['queue'],self.review['todo_sha256'])
        self.assertEqual(self.plan['tail_sha256'],sha(route.TAIL))
        self.assertEqual(self.plan['checkpoint_sha256'],sha(route.CHECK))
        self.assertEqual(self.plan['previous_tail_sha256'],sha(route.PREVIOUS))
        group=self.plan['selected']+self.rest['independent']
        def identity(x):
            return x['file'],x['sha256'],x['lo'],x['size']
        independent=Counter(identity(x) for x in self.intervals if x['kind']=='independent')
        self.assertEqual(Counter(map(identity,group)),independent)
        self.assertEqual(Counter(map(identity,self.rest['excluded_overlap'])),
                         Counter(identity(x) for x in self.intervals if x['kind']=='overlap'))
        self.assertEqual((len(self.plan['selected']),len(self.rest['independent']),len(self.rest['excluded_overlap'])),
                         (624,25,58))
        self.assertEqual(len(self.rest['zero_intersection_files']),2)
        self.assertEqual(self.rest['zero_intersection_files'],
                         [x['file'] for x in self.rest['independent'] if not (x['pending'] or x['review'])])

    def test_replay_needs_and_priority(self):
        pool={x['file']:x for x in self.plan['selected']+self.rest['independent']+self.rest['excluded_overlap']}
        counts=[(i,pool[x['file']]['pending'],pool[x['file']]['review'])
                for i,x in enumerate(self.intervals) if x['kind']!='stored']
        # Stored and unrouted groups are aggregate checks only; they cannot enter the selection.
        stored=next(i for i,x in enumerate(self.intervals) if x['kind']=='stored')
        counts.extend([(stored,38887,3804),(-1,1,0)])
        with patch.object(route,'count_needs',return_value=counts):
            plan,rest=route.plan()
        self.assertEqual(dict(plan,tail_sha256=sha(route.TAIL)),self.plan)
        self.assertEqual(rest,self.rest)
        for off in range(0,624,24):
            group=plan['selected'][off:off+24]
            self.assertEqual(Counter(x['reason'] for x in group),dict(pending=12,review=8,grid=4))
            self.assertTrue(all(x['pending']>0 or x['review']>0 for x in group))
        self.assertEqual(plan['totals'],dict(size=20399034751,pending=234162,review=0))
        self.assertEqual(rest['totals'],dict(size=623610306,pending=542,review=0))
        self.assertEqual(rest['counts_by_status']['overlap']['pending'],155526)
        for key,total in [('pending',self.review['bodies']['not_covered']),('review',self.review['all_queues'])]:
            self.assertEqual(sum(x[key] for x in rest['counts_by_status'].values()),total)

    def test_no_empty_slot_padding(self):
        rows=[dict(file=str(i),pending=int(i<623),review=0,lo=i,size=1,sha256='0'*64) for i in range(649)]
        with self.assertRaises(ValueError):
            route.select(rows)
        for row in rows[623:631]:
            row['review']=1
        selected,tail=route.select(rows)
        self.assertTrue(all(x['review']==1 for x in selected[12:20]))
        self.assertEqual(len(tail),25)
        with self.assertRaises(AssertionError):
            route.classify(self.review,self.intervals,[(0,429118,3811)])

    def test_two_hosts(self):
        self.assertEqual(alloc.reservations(),self.hosts)
        self.assertEqual(sha(alloc.PLAN),'16f7678c721f9c1b9daf12cfad3b8995018be24b1249c7c3382e9e53b9458c22')
        self.assertEqual(self.hosts['source_bytes'],dict(gpu04=5156840189,gpu05=15242194562))
        self.assertEqual(self.hosts['pending_jobs'],[])
        for first in range(2485,3109,24):
            counts=Counter()
            for n in range(first,first+24):
                job=self.hosts['jobs'][f'p{n}']
                ref=self.plan['selected'][n-2485]
                self.assertEqual((job['file'],job['bytes'],job['sha256']),(ref['file'],ref['size'],ref['sha256']))
                counts[job['host']]+=1
            self.assertEqual(counts,dict(gpu04=8,gpu05=16))


if __name__=='__main__':
    unittest.main()
