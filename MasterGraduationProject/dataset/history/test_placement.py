"""Offline placement and staging tests. No network access or queue writes."""
import json,threading,unittest
from unittest.mock import patch
import placement as p
import extend_bodies as pipeline
import continue_ranges as queue
import audit_body_queue as monitor
from next_archives import signed_input
from storage_budget import check,LIMIT,TARGET

class TestPlacement(unittest.TestCase):
    def test_combined_bytes_and_balance(self):
        def node(n):return dict(bytes=n,parts={'data':n},changed_during_scan=0)
        self.assertEqual((LIMIT,TARGET),(750_000_000_000,700_000_000_000))
        h=dict(gpu04=node(LIMIT*55//100),gpu05=node(LIMIT*45//100))
        self.assertTrue(check(h)['within_balance_target'])
        self.assertTrue(check(h)['within_budget'])
        h['gpu04']=node(LIMIT*55//100+1)
        self.assertFalse(check(h)['within_balance_target'])
        self.assertFalse(check(h)['within_budget'])
        self.assertEqual(check(h)['preferred_host'],'gpu05')

    def test_lighter_node_receives_more(self):
        sizes=[1_000_000]*24
        for a,b in [p.HOSTS,p.HOSTS[::-1]]:
            hosts=p.allocate(sizes,{a:230*10**9,b:95*10**9})
            self.assertGreater(hosts.count(b),hosts.count(a))
            self.assertIn(hosts.count(b),range(13,17))
        self.assertEqual(p.allocate(sizes,{h:200*10**9 for h in p.HOSTS}).count('gpu05'),12)
        with self.assertRaises(ValueError):p.allocate([0]*24,{h:0 for h in p.HOSTS})

    def test_pinned_disjoint_sets(self):
        p.verify_reservations()
        seen={r['file'] for r in pipeline.read(p.R/'catalog_xml660_months18.json')['routes']}
        self.assertEqual(len(seen),662)
        all_bytes=dict.fromkeys(p.HOSTS,0)
        for first in range(661,1045,24):
            rows=pipeline.read(p.R/f'ranges_{first}_{first+23}.json')
            self.assertEqual(len(rows),24)
            orig=pipeline.choices(first)
            for idx,(r,s) in enumerate(zip(rows,orig,strict=True),first):
                self.assertEqual(r['job'],f'p{idx}')
                self.assertNotIn(r['file'],seen)
                seen.add(r['file'])
                self.assertEqual((s['file'],s['official_sha256'],int(s['bytes'])),(r['file'],r['sha256'],r['bytes']))
                self.assertEqual(r['host'],p.host_for(idx,r['sha256']))
                if idx<=900:self.assertEqual(r['host'],'gpu04' if idx%2 else 'gpu05')
                else:all_bytes[r['host']]+=r['bytes']
        self.assertEqual(len(seen),1046)
        self.assertEqual(all_bytes,json.loads(p.PLAN.read_bytes())['source_bytes'])
        with self.assertRaises(ValueError):p.host_for(3109)
        with self.assertRaises(ValueError):p.host_for(1044,'wrong')

    def test_prepared_header_must_match_archive_identity(self):
        r=pipeline.choices(661)[0]
        self.assertEqual(signed_input(660,r)['job'],'p661')
        with self.assertRaises(ValueError):
            signed_input(660,dict(r,official_sha256='0'*64))

    def test_disagreeing_prior_receipt_stops_dispatch(self):
        self.assertEqual(len(pipeline.committed_routes(708)),708)
        original=pipeline.read
        def wrong(path):
            val=original(path)
            if path.name=='gpu05_xml708_months18_catalog.json':
                val['hashes']={}
            return val
        with patch.object(pipeline,'read',side_effect=wrong),self.assertRaises(AssertionError):
            pipeline.committed_routes(708)

    def test_old_progress_and_new_raw_inputs_never_overlap(self):
        import sys
        from pathlib import Path
        from unittest.mock import Mock
        parent,_=monitor.previous_report()
        self.assertTrue(684<=parent['verified']<=900)
        current=pipeline.read(p.R/'ranges_901_924.json')
        received=Mock()
        planned={r['file'] for r in p.verify_reservations()['jobs'].values()}
        def check_source(name):
            self.assertIn(name,planned)
            return Path('no-local-raw-in-this-test')
        real=monitor.load_json
        def frozen_guard(path):
            if path.name=='guarded_status.json':
                return dict(continuous=parent['integrated_through'],additional=[],bodies=parent['bodies'])
            return real(path)
        with patch.object(sys,'argv',['audit','--after900','--inherit900']), \
             patch.object(monitor,'home',Path('no-proofs-for-this-test')), \
             patch.object(monitor,'load_json',side_effect=frozen_guard), \
             patch.object(monitor,'source',side_effect=check_source) as sources, \
             patch.object(monitor,'js',received),patch('builtins.print'):
            monitor.snapshot({})
        self.assertEqual(sources.call_count,144)
        output=received.call_args.args[1]
        self.assertEqual(sum(b['planned'] for b in output['batches'].values()),1044)
        self.assertEqual(output['verified'],sum(b['verified'] for b in output['batches'].values()))
        self.assertEqual(output['verified'],parent['verified'])
        self.assertEqual(current[0]['job'],'p901')

    def test_overlap_prepares_only_pinned_inputs(self):
        first=709
        rows=pipeline.read(p.R/'ranges_733_756.json')
        def prepare(i,r):
            item=rows[i-732]
            self.assertEqual(item['file'],r['file'])
            return item
        with patch.object(pipeline,'prepare_input',side_effect=prepare) as prep, \
             patch.object(pipeline.fetch,'get_one'),patch.object(pipeline,'ensure_space'), \
             patch.object(pipeline,'process_one') as decoder,patch.object(pipeline,'P') as fake, \
             patch('builtins.print'):
            (fake/'logs'/'marker').is_file.return_value=True
            pipeline.prefetch_next(first,threading.Event(),stage=True)
            self.assertEqual(prep.call_count,24)
            self.assertEqual({call.args[0]+1 for call in prep.call_args_list},set(range(733,757)))
            decoder.assert_not_called()

    def test_reserved_boundaries_do_not_launch_uploads(self):
        with patch.object(pipeline,'choices',side_effect=AssertionError('cross-batch writer')):
            for i in (733,877,1021):
                pipeline.prefetch_next(i,threading.Event(),stage=True)

    def test_early_window_never_decodes_or_crosses_owner(self):
        with patch.object(queue,'early_window',side_effect=['idle','normal']), \
             patch.object(queue.fetch,'get_one') as download,patch.object(queue,'ensure_space'), \
             patch('next_archives.prepare_input') as send,patch.object(queue,'extend') as decode,patch('builtins.print'):
            queue.early_inputs()
            self.assertEqual(download.call_count,1)
            self.assertEqual(send.call_count,1)
            self.assertIn(send.call_args.args[0]+1,range(901,925))
            self.assertEqual(p.host_for(send.call_args.args[0]+1),'gpu05')
            decode.assert_not_called()

if __name__=='__main__':unittest.main()
