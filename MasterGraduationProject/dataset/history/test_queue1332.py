import unittest, sys, json
from unittest.mock import patch
import placement1332 as alloc
import placement, continue_ranges, extend_bodies as work
from base import R


class NextQueue(unittest.TestCase):
    def test_all_reserved(self):
        plan=json.loads(alloc.PLAN.read_bytes())
        self.assertEqual(alloc.reservations(), plan)
        files={r['file'] for r in work.read(R/'catalog_xml876_months18.json')['routes']}
        with patch.object(sys,'argv',['offline','--after1044']):
            self.assertEqual(list(continue_ranges.batches()),list(range(1045,1333,24)))
        for lo in range(877,1333,24):
            batch=work.read(R/f'ranges_{lo}_{lo+23}.json')
            official=work.choices(lo)
            for n,(x,y) in enumerate(zip(batch,official,strict=True),lo):
                self.assertNotIn(x['file'],files)
                files.add(x['file'])
                self.assertEqual((x['file'],x['bytes'],x['sha256'],x['host']),
                    (y['file'],int(y['bytes']),y['official_sha256'],placement.host_for(n,y['official_sha256'])))
                if n>=1045:
                    self.assertEqual(dict(plan['jobs'][x['job']],job=f'p{n}'),x)
            for host in ('gpu04','gpu05'):
                self.assertIn(sum(x['host']==host for x in batch),range(8,17))
        self.assertEqual(len(files),1334)
        self.assertRaises(ValueError,placement.host_for,1045,'0'*64)
        self.assertRaises(ValueError,placement.host_for,3109)

    def test_uncapped_and_no_prefetch_across_owner(self):
        hosts=alloc.assign([10**9]*24,dict(gpu04=10**12,gpu05=2*10**12))
        self.assertEqual(hosts.count('gpu04'),16)
        with patch.object(work,'choices',side_effect=RuntimeError):
            for start in (1021,1309):
                work.prefetch_next(start,None)
        self.assertEqual('xml1332_months18'[3:-9],'1332')
