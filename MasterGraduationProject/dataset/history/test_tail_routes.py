"""Reproduce 3108 routing offline. Never send a request or modify a receipt."""
from collections import Counter
from copy import deepcopy
import csv
import gzip
import unittest
from unittest.mock import patch

import tail_routes as t


class TailRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report=t.load(t.OUT)
        cls.archives=cls.report['archives']
        cls.clusters=cls.report['clusters']
        cls.status,cls.full,cls.pieces,cls.stored,cls.split=t.anchors()
        cls.ranges,_,_=t.group(cls.full,cls.pieces,cls.stored)

    def test_rebuilt_unchanged_offline(self):
        with patch.object(t,'capture',side_effect=AssertionError('network')):
            report,body=t.build()
        self.assertEqual(report,self.report)
        self.assertEqual(body,t.NEEDS.read_bytes())
        for path,h in report['pins'].items():
            self.assertEqual(t.sha(t.D/path),h)
        self.assertFalse(any(report[key] for key in ('draw_allowed','sample_drawn','integrated','membership_changed')))

    def test_partition_and_labels(self):
        yearly=Counter(row['file'] for row in self.full+self.pieces)
        remaining=Counter(a['file'] for a in self.archives)
        self.assertEqual(Counter(self.stored.keys())+remaining,yearly)
        self.assertEqual(Counter(x for c in self.clusters for x in c['files']),remaining)
        self.assertEqual(Counter(x for c in self.clusters for x in c['split_page_ids']),Counter(self.split))
        self.assertEqual([a['lo'] for a in self.archives if a['descending_labels']],[40297,564696])
        self.assertEqual([c['split_page_ids'] for c in self.clusters if len(c['split_page_ids'])>1],
                         [[2535875,2535910],[5137507,5149102]])
        self.assertEqual(sum(c['bytes'] for c in self.clusters),7421785035)
        self.assertEqual(Counter(a['kind'] for a in self.archives),dict(independent=25,overlap=58,revision_piece=256))
        self.assertEqual(sum(c['kind']=='independent' and not c['pending'] for c in self.clusters),2)

    def test_signed_p06_no_reinsert(self):
        signed,=[c for c in self.clusters if c['signed_roots']]
        self.assertEqual((signed['split_page_ids'],signed['pending'],signed['review']),([4848272],1,0))
        self.assertEqual(len(signed['files']),2)
        ref,=signed['signed_roots']
        self.assertEqual((ref['job'],ref['host']),('p06','gpu05'))
        self.assertNotIn(ref['file'],{a['file'] for a in self.archives})
        self.assertEqual(signed['root'],ref['file'])
        for a in self.archives:
            if a['cluster_id']==signed['cluster_id']:
                self.assertEqual((a['lo'],a['hi'],a['host'],a['kind']),(4848272,4848272,'gpu05','revision_piece'))

    def test_no_nearest_range_fallback(self):
        starts=sorted(self.ranges)
        for lo,r in self.ranges.items():
            self.assertEqual(t.bucket(lo,starts,self.ranges),lo)
            self.assertEqual(t.bucket(r['hi'],starts,self.ranges),lo)
        for page in [0,31067463,31067464,self.ranges[starts[-1]]['hi']+1]:
            self.assertEqual(t.bucket(page,starts,self.ranges),-1)
        invalid=dict(self.pieces[0],start_page='31067464',end_page='31067464')
        with self.assertRaises(AssertionError):
            t.group(self.full,self.pieces+[invalid],self.stored)

    def test_reject_inconsistent_cluster_host(self):
        plan=t.load(t.PLACEMENT)
        self.assertEqual(plan['items'][0]['kind'],'revision_piece')
        plan['items'][0]['host']='gpu04' if plan['items'][0]['host']=='gpu05' else 'gpu05'
        with patch.object(t,'load',return_value=plan),self.assertRaises(AssertionError):
            t.check_placement(deepcopy(self.archives),deepcopy(self.clusters),self.ranges)

    def test_recount_private_csv_per_page(self):
        count=Counter()
        cluster_count=Counter()
        previous=0
        with gzip.open(t.NEEDS,'rt',encoding='utf-8',newline='') as f:
            for r in csv.DictReader(f):
                page=int(r['page_id'])
                self.assertGreater(page,previous)
                previous=page
                self.assertTrue(r['reason'])
                if r['route_kind']=='outside':
                    self.assertEqual((page,r['lo'],r['hi'],r['archive_file']),(31067464,'','',''))
                self.assertEqual(bool(r['cluster_id']),r['route_kind'] in ('independent','overlap') or r['is_split_page']=='1')
                count[(r['need'],bool(r['cluster_id']))]+=1
                if r['cluster_id']: cluster_count[(r['cluster_id'],r['need'])]+=1
        self.assertEqual(count,{('pending',True):156069,('pending',False):39243,
                                ('review',True):8,('review',False):3861})
        for c in self.clusters:
            for need in ['pending','review']:
                self.assertEqual(cluster_count[(c['cluster_id'],need)],c[need])
        summary=self.report['totals']
        self.assertEqual(summary['by_main_range']['stored']['pending_without_xml'],39243)
        self.assertEqual(summary['by_main_range']['stored']['review_without_xml'],1082)
        self.assertEqual(summary['reasons']['pending']['signed_range_no_opening_xml'],39242)
        self.assertEqual(summary['reachable_unique']['fixed_review'],6)
        self.assertEqual(summary['unreachable_unique']['fixed_review'],1788)


if __name__=='__main__':
    unittest.main()
