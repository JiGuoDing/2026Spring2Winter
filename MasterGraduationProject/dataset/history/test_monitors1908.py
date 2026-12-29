"""Read installed metadata, never send network requests or change queue files."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import audit_body_queue as audit
import follow_release_checks_after1332 as release


class Follow1908(unittest.TestCase):
    def test_prior_and_next_boundaries(self):
        self.assertEqual(release.ENDS, range(1356, 1909, 24))
        self.assertEqual(release.LOG.name, 'resume1908a28.out')
        self.assertEqual(release.verified_checkpoint(1332)['stats']['through'], 1332)
        self.assertEqual(set(release.distribution(1332)), {'gpu04','gpu05'})
        for n in (1332,1333,1909,1932):
            with self.assertRaises(AssertionError):
                release.summarize(n)

    def test_mixed_inheritance_fails_closed(self):
        flags = ['audit','--after1332','--inherit1332']
        for extra in ('--after1044','--inherit900','--inherit1044'):
            with patch.object(sys,'argv',flags+[extra]), patch.object(audit,'js') as publish:
                with self.assertRaises(ValueError):
                    audit.snapshot({})
                publish.assert_not_called()

    def test_new_ranges_have_no_overlap(self):
        reserved, selected = audit.new_reservations(1332)
        self.assertEqual(len(reserved),1334)
        self.assertEqual(len({r['file'] for r in selected}),576)
        self.assertTrue(reserved.isdisjoint(r['file'] for r in selected))
        for offset in range(0,576,24):
            start = 1333+offset
            plan = [dict(file=r['file'],bytes=r['size'],sha256=r['sha256'],job=f'p{i}',
                         host='gpu04' if i%2 else 'gpu05')
                    for i,r in enumerate(selected[offset:offset+24],start)]
            audit.check_batch(plan,start,selected,reserved,1332)
            with self.assertRaises(AssertionError):
                audit.check_batch(plan,start,selected,reserved,1332)

    def test_only_new_576_archives_are_probed(self):
        if not (audit.R/'ranges_1885_1908.json').exists():
            self.skipTest('awaiting the 24 signed plans')
        parent, pin = audit.previous_report(1332)
        read = audit.load_json
        def frozen(path):
            if path.name=='guarded_status.json':
                return dict(continuous=1332,additional=[],bodies=parent['bodies'])
            return read(path)
        with patch.object(sys,'argv',['audit','--after1332','--inherit1332']), \
                patch.object(audit,'home',Path('absent-test-proofs')), \
                patch.object(audit,'source',return_value=Path('absent-test-archive')) as probe, \
                patch.object(audit,'load_json',side_effect=frozen), \
                patch.object(audit,'js') as publish,patch('builtins.print'):
            self.assertFalse(audit.snapshot({}))
        dest,out = publish.call_args.args
        self.assertEqual(dest.name,'body_queue1908.json')
        self.assertEqual(out['inherited']['sha256'],pin)
        self.assertEqual(out['inherited']['path'],'body_queue1332.json')
        self.assertEqual(sum(b['planned'] for b in out['batches'].values()),1908)
        self.assertEqual([c.args[0] for c in probe.call_args_list],
                         [r['file'] for r in audit.new_reservations(1332)[1]])
        for key in ('verified','integrated_through','counts','bodies'):
            self.assertEqual(out[key], parent[key])


if __name__=='__main__':
    unittest.main()
