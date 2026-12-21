"""Checks for experiment one's online decisions and validation-only lock."""
import unittest
from datetime import datetime, timedelta, timezone

from sim.c4_queue_and_runner import SimConfig, run_simulation
from sim.contracts import OnlineViewGuard
from sim.online_cluster import RiskGateC1, verify_lightweight_subject_consistency
from sim.run_safe_reuse import MODE, VAL, choose, resources, settings
from sim.safe_reuse import ReusePolicy


class SafeReuseTests(unittest.TestCase):
    def test_boundary_and_notifications(self):
        p = ReusePolicy(True, budget=1.5, daily_counts=(("sales", 24), ("ops", 12)))
        origin, _ = p.window("sales", 100, 4)
        self.assertEqual(origin, p.window("sales", 7300, 5)[1])
        self.assertLess(origin, p.window("sales", 7301, 5)[1])
        self.assertLess(origin, p.window("sales", 101, 7)[1])
        self.assertLess(origin, p.window("sales", 10901, 4)[1])
        self.assertGreater(p.window("ops", 100, 4)[0], p.window("ops", 7301, 5)[1])
        with self.assertRaises(KeyError):
            p.window("missing", 0, 0)
        for invalid in (dict(budget=1), dict(budget=0, daily_counts=(("sales", 1),)),
                        dict(ttl_minutes=60, budget=1), dict(ttl_minutes=-1),
                        dict(budget=1, daily_counts=(("sales", 0),))):
            with self.assertRaises(ValueError):
                ReusePolicy(**invalid)

    def test_subject_prior_preserves_floors_and_conflict_veto(self):
        q = "2024-04-01 至 2024-04-30 期间，订单的净金额合计是多少？"
        req = OnlineViewGuard("request", dict(query_text=q, domain="sales"), {"query_text", "domain"})
        gate = RiskGateC1(mode=MODE)

        def decision(other, sim):
            match = verify_lightweight_subject_consistency(req, other, "sales")
            return gate.allow_semantic_reuse(req, "c", sim, 0, 100, candidate_query_text=other,
                                             candidate_domain="sales", subject_match=match)[0]

        self.assertFalse(decision(q, .9199))
        self.assertTrue(decision(q, .92))
        self.assertFalse(decision(q.replace("订单", "退款"), .9999))
        self.assertFalse(decision(q.replace("04-01", "04-02"), .9999))
        self.assertFalse(gate.eval_prior_only_allowed(.95, 100, subject_match=None))
        self.assertTrue(gate.eval_prior_only_allowed(.95, 100, subject_match=True))
        self.assertFalse(gate.eval_prior_only_allowed(.999, 100, subject_match=False))
        gate.record_feedback("sales", "c", 0, False)
        self.assertFalse(decision(q, .92))

    def test_validation_constraint_and_ties(self):
        rows = [dict(strategy="base", unsafe_reuses=5, budget=None)]
        rows += [dict(strategy="grid", safe=s, unsafe_reuses=u, budget=b)
                 for s, u, b in [(7, 6, 4), (6, 5, 3), (6, 4, 2), (6, 4, 1)]]
        self.assertEqual(choose(rows, "base"), 1)
        with self.assertRaises(ValueError):
            choose(rows[:2], "base")

    def test_no_ttl_renewal_or_semantic_bypass(self):
        self.assertEqual(self.replay(ReusePolicy(True, ttl_minutes=60), [0, 3600, 3601]),
                         ["miss", "exact", "miss"])

    def test_notification_during_generation_and_domain_isolation(self):
        bundle, _ = resources()
        d = bundle.get_stream(VAL)[0]["domain"]
        policy = ReusePolicy(True, budget=.5, daily_counts=((d, 1),))
        self.assertEqual(self.replay(policy, [0, 60], d), ["miss", "miss"])
        self.assertEqual(self.replay(policy, [0, 60], "unrelated"), ["miss", "exact"])
        self.assertEqual(self.replay(policy, [0, 60], "unrelated", True), ["miss", "exact"])

    def replay(self, policy, offsets, domain=None, scramble=False):
        bundle, cost = resources()
        start = datetime(2024, 5, 15, tzinfo=timezone.utc)
        def ts(t):
            return (start + timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%SZ")
        first = bundle.get_stream(VAL)[0]
        requests = [dict(first, req_id=str(i), timestamp=ts(t)) for i, t in enumerate(offsets)]
        if scramble:
            for r in requests:
                r["eval_only"] = dict(r["eval_only"], task_id=r["req_id"], gold_doc_ids=[])
        updates = []
        if domain:
            updates.append(dict(bundle.get_updates(VAL)[0], timestamp=ts(1), doc_id="other",
                                domain=domain, changed_chunk_ids=["other#one"]))
        options = dict(settings(), arrival_compression=1.0)
        trace = []
        run_simulation(bundle, SimConfig(stream_name=VAL, c1_mode=MODE, **options), cost,
                       raws_override=requests, updates_override=updates, reuse_policy=policy, outcomes=trace)
        return [t[1] for t in trace]
