"""Offline checks for bounded, independent host dispatch and single-writer safety."""
from collections import Counter
from threading import Event, Lock, get_ident
import unittest
from unittest.mock import Mock

import extend_bodies


def batch():
    return [
        dict(job=f'p{i}', host='gpu04' if i % 2 else 'gpu05',
             file=f'archive-{i}.xml.7z', sha256=f'{i:064x}', bytes=1000 + i)
        for i in range(637, 661)
    ]


class HostDispatch(unittest.TestCase):
    def test_per_host_limit_and_parallelism(self):
        for limit in (1, 2, 4, 6, 12):
            with self.subTest(limit=limit):
                plan = batch()
                active, peak = Counter(), Counter()
                lock, full = Lock(), Event()

                def handle(ref):
                    host = ref['host']
                    with lock:
                        active[host] += 1
                        peak[host] = max(peak[host], active[host])
                        if all(active[h] >= limit for h in ('gpu04', 'gpu05')):
                            full.set()
                    try:
                        if not full.wait(5):
                            full.set()
                            raise TimeoutError('host workers could not run simultaneously')
                        return ref['sha256']
                    finally:
                        with lock:
                            active[host] -= 1

                kwargs = {} if limit == 2 else {'workers_per_host': limit}
                ok, errors = extend_bodies.dispatch_by_host(plan, handle, **kwargs)
                self.assertEqual(errors, {})
                self.assertEqual(peak, {'gpu04': limit, 'gpu05': limit})
                self.assertEqual(ok, {r['job']: r['sha256'] for r in plan})

    def test_slow_host_does_not_block_the_other(self):
        plan = batch()
        release = Event()
        other = {r['job'] for r in plan if r['host'] == 'gpu05'}

        def handle(ref):
            if ref['host'] == 'gpu05':
                other.remove(ref['job'])
                if not other:
                    release.set()
            elif not release.wait(5):
                release.set()
                raise TimeoutError('a blocked host stalled the other queue')
            return ref['file']

        ok, errors = extend_bodies.dispatch_by_host(plan, handle, workers_per_host=1)
        self.assertEqual(errors, {})
        self.assertEqual(ok, {r['job']: r['file'] for r in plan})
        self.assertFalse(other)

    def test_one_failure_is_reported_without_redispatch(self):
        plan, calls, lock = batch(), [], Lock()
        writer = get_ident()
        counts = []

        def on_result(successes, failures):
            self.assertEqual(get_ident(), writer)
            self.assertTrue(successes.keys().isdisjoint(failures))
            counts.append(len(successes) + len(failures))

        def handle(ref):
            with lock:
                calls.append(ref['job'])
            if ref['job'] == 'p637':
                raise RuntimeError('invalid checksum')
            return ref['bytes']

        ok, errors = extend_bodies.dispatch_by_host(plan, handle, on_result=on_result)
        self.assertEqual(counts, list(range(1, 25)))
        self.assertEqual(set(errors), {'p637'})
        self.assertIn('invalid checksum', errors['p637'])
        self.assertEqual(ok, {r['job']: r['bytes'] for r in plan[1:]})
        self.assertCountEqual(calls, [r['job'] for r in plan])

    def test_two_failures_stop_new_work(self):
        plan, calls, lock = batch(), [], Lock()

        def fail(ref):
            with lock:
                calls.append(ref['job'])
            raise RuntimeError('unavailable')

        ok, errors = extend_bodies.dispatch_by_host(plan, fail, workers_per_host=1)
        self.assertFalse(ok)
        self.assertGreaterEqual(len(errors), 2)
        # One task on the other host may already have started at the second error.
        self.assertLessEqual(len(calls), 3)
        self.assertCountEqual(calls, errors.keys())

    def test_reject_invalid_or_duplicate_jobs_before_start(self):
        for bad in ({'job': 'p637'}, {'job': 'p638'}, {'job': '../p660'},
                    {'job': 'not_a_job'}, {'host': 'other'}):
            with self.subTest(bad=bad):
                plan = batch()
                plan[-1].update(bad)
                handle = Mock()
                with self.assertRaises((ValueError, AssertionError)):
                    extend_bodies.dispatch_by_host(plan, handle)
                handle.assert_not_called()

    def test_invalid_capacity_rejected_before_start(self):
        for limit in (0, -1, 13, True, 1.5):
            with self.subTest(limit=limit):
                handle = Mock()
                with self.assertRaises(ValueError):
                    extend_bodies.dispatch_by_host(batch(), handle, workers_per_host=limit)
                handle.assert_not_called()

    def test_capacity_reserves_headroom(self):
        capacity=extend_bodies.worker_capacity
        self.assertEqual(capacity(64,4,400*10**9),12)
        self.assertEqual(capacity(64,28,400*10**9),6)
        self.assertEqual(capacity(64,33,400*10**9),4)
        self.assertEqual(capacity(64,51,400*10**9),1)
        self.assertEqual(capacity(64,1,8*10**9),1)


if __name__ == '__main__':
    unittest.main()
