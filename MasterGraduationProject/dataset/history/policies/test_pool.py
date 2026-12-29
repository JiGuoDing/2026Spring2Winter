"""Run from dataset/history with python -B -m unittest policies.test_pool.

Use four-byte objects unless a test explicitly specifies a larger value.
All costs are synthetic and fixed before the first cache operation.
"""
import unittest

from policies.pool import Priority


def pool(policy, limit=64):
    calibration = dict(median=3., mean=5., by_tool={
        "A": dict(median=1., mean=2.),
        "B": dict(median=4., mean=6.),
        "C": dict(median=20., mean=24.),
    })
    return Priority(limit, policy, calibration)


def put(p, key, path, blob=b"[0]", *, source="first", arrival=False):
    p.put(key, blob, source, arrival, path)


class Costs(unittest.TestCase):
    def test_global_median_for_basic_tools_and_group_median_for_basic_answers(self):
        p = pool("gdsf")
        put(p, b"a", "A")
        put(p, b"b", "B")
        put(p, b"r", (("A", b"a"), ("B", b"b")))
        self.assertEqual(p.rank[b"a"][0], 3 / 4)
        self.assertEqual(p.rank[b"b"][0], 3 / 4)
        self.assertEqual(p.rank[b"r"][0], (1 + 4) / 4)
        self.assertEqual(p.get(b"r"), ([0], "first"))
        self.assertEqual(p.rank[b"r"][0], 2 * (1 + 4) / 4)
        self.assertEqual(p.freq, {b"a": 1, b"b": 1, b"r": 2})

    def test_avoided_cost_uses_actual_keys_and_never_touches_dependencies(self):
        p = pool("avoided")
        # Same tool name but a different argument list, version or tenant.
        put(p, b"a", "A")
        put(p, b"x", "B")
        self.assertEqual(p.rank[b"a"][0], 2 / 4)
        self.assertEqual(p.rank[b"x"][0], 6 / 4)
        prior = dict(p.rank)
        put(p, b"r", (("A", b"a"), ("B", b"b")))
        self.assertEqual(p.rank[b"r"][0], 6 / 4)
        self.assertEqual([p.rank[k] for k in prior], list(prior.values()))
        put(p, b"b", "B")
        # Only a real reuse or refresh of r is allowed to recompute its score.
        self.assertEqual(p.rank[b"r"][0], 6 / 4)
        self.assertEqual(p.get(b"r"), ([0], "first"))
        self.assertEqual(p.rank[b"r"][0], 0.)
        self.assertEqual(p.freq, {b"a": 1, b"x": 1, b"b": 1, b"r": 2})
        self.assertEqual([p.rank[k] for k in prior], list(prior.values()))

    def test_missing_calibration_falls_back_to_domain_and_bytes_include_key(self):
        for policy, cost in (("gdsf", 3.), ("avoided", 5.)):
            with self.subTest(policy=policy):
                p = pool(policy)
                value = '"页"'.encode("utf8")
                put(p, b"tool", "unknown", value)
                put(p, b"r", (("unknown", b"other"),))
                self.assertEqual(p.rank[b"tool"][0], cost / 9)
                self.assertEqual(p.rank[b"r"][0], cost / 4)
                self.assertEqual(p.size, 13)

    def test_evicted_dependency_reenters_estimate_only_on_answer_hit(self):
        p = pool("avoided", 8)
        put(p, b"r", (("A", b"a"), ("B", b"b")))
        put(p, b"a", "A")
        p.get(b"r")
        self.assertEqual(p.rank[b"r"][0], 2 * 6 / 4)
        put(p, b"x", "B")
        self.assertEqual(p.get(b"a"), (None, None))
        self.assertEqual(p.age, 2 / 4)
        self.assertEqual(p.rank[b"r"][0], 2 * 6 / 4)
        p.get(b"r")
        self.assertEqual(p.rank[b"r"][0], 2 / 4 + 3 * (2 + 6) / 4)

    def test_final_only_paths_have_no_tool_keys_to_deduct(self):
        for policy, cost in (("gdsf", 1 + 4), ("avoided", 2 + 6)):
            with self.subTest(policy=policy):
                p = pool(policy)
                put(p, b"r", (("A", None), ("B", None)))
                self.assertEqual(p.rank[b"r"][0], cost / 4)
                p.get(b"r")
                self.assertEqual(p.rank[b"r"][0], 2 * cost / 4)


class Admission(unittest.TestCase):
    def test_reject_restores_earlier_victim_and_does_not_move_clock(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                put(p, b"a", (("A", b"missing"),))
                put(p, b"b", "B")
                p.get(b"b")
                prior = (list(p.data.items()), dict(p.freq), dict(p.rank))
                # The candidate needs both residents. Its H exceeds a's but
                # not b's, so removing even the first victim would be a bug.
                put(p, b"r", (("B", b"other"),), b"[12345]")
                self.assertEqual((list(p.data.items()), p.freq, p.rank), prior)
                self.assertEqual((p.age, p.size, p.stats["evicted"]), (0., 8, 0))
                self.assertEqual((p.stats["rejected"], p.stats["rollback"]), (1, 1))
                self.assertEqual(p.get(b"r"), (None, None))
                # The next admission actually needs the rolled-back victim.
                put(p, b"x", (("A", b"missing"),))
                self.assertEqual(set(p.data), {b"x", b"b"})
                self.assertEqual(p.age, prior[2][b"a"][0])

    def test_committed_age_uses_last_victim_but_new_rank_uses_original_age(self):
        for policy, last, cost in (("gdsf", 3 / 4, 20.), ("avoided", 6 / 4, 24.)):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                put(p, b"a", (("A", b"missing"),))
                put(p, b"b", "B")
                put(p, b"r", (("C", b"other"),), b"[12345]")
                self.assertEqual(set(p.data), {b"r"})
                self.assertEqual(p.freq, {b"r": 1})
                self.assertEqual(p.stats["evicted"], 2)
                self.assertEqual(p.age, last)
                self.assertEqual(p.rank[b"r"][0], cost / 8)
                p.get(b"r")
                self.assertEqual(p.rank[b"r"][0], last + 2 * cost / 8)
                self.assertEqual((p.size, p.peak), (8, 8))

    def test_equal_score_evicts_oldest_access_not_smallest_key(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                put(p, b"z", "A")
                put(p, b"a", "A")
                put(p, b"d", "A")
                self.assertEqual(set(p.data), {b"a", b"d"})
                self.assertEqual(p.age, p.rank[b"d"][0])

    def test_refresh_keeps_frequency_and_replaces_source_without_aging(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                put(p, b"x", "A")
                p.get(b"x")
                before = p.rank[b"x"][0]
                put(p, b"x", "A", source="second")
                self.assertEqual(p.freq[b"x"], 2)
                self.assertEqual(p.rank[b"x"][0], before)
                self.assertEqual((p.age, p.size), (0., 4))
                self.assertEqual(p.get(b"x"), ([0], "second"))
                self.assertEqual(p.freq[b"x"], 3)
                with self.assertRaises(ValueError):
                    put(p, b"x", "A", b"[1]")
                with self.assertRaises(ValueError):
                    put(p, b"x", "B")

    def test_heap_rebuild_preserves_hot_rank_and_discards_obsolete_priorities(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                put(p, b"h", "A")
                put(p, b"a", "A")
                for _ in range(300):
                    p.get(b"h")
                put(p, b"z", "A")
                self.assertEqual(p.freq, {b"h": 301, b"z": 1})
                self.assertEqual(set(p.rank), {b"h", b"z"})
                self.assertEqual(p.stats["evicted"], 1)

    def test_expiry_drops_ranks_and_frequency_without_advancing_age(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 8)
                p.advance(1)
                put(p, b"a", "A", arrival=True)
                put(p, b"d", "A")
                p.get(b"a")
                p.advance(1)
                self.assertEqual(p.freq[b"a"], 2)
                p.advance(2)
                self.assertEqual((p.age, p.size, p.stats["expired"]), (0., 4, 1))
                self.assertEqual(p.get(b"a"), (None, None))
                self.assertEqual(set(p.rank), {b"d"})
                self.assertEqual(p.freq, {b"d": 1})
                put(p, b"a", "A", source="new", arrival=True)
                self.assertEqual(p.freq[b"a"], 1)
                put(p, b"x", "A")
                self.assertEqual(set(p.data), {b"a", b"x"})

    def test_oversized_object_bypasses_pool_even_when_expensive(self):
        for policy in ("gdsf", "avoided"):
            with self.subTest(policy=policy):
                p = pool(policy, 4)
                put(p, b"a", "A")
                put(p, b"xx", (("C", b"other"),))
                self.assertEqual((p.size, p.peak, p.age), (4, 4, 0.))
                self.assertEqual(set(p.data), {b"a"})
                self.assertEqual(p.stats["oversize"], 1)
                self.assertEqual(p.stats["evicted"], 0)


if __name__ == "__main__":
    unittest.main()
