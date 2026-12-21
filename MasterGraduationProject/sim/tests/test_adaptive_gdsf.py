"""Exercise answer gating through the actual byte simulator and foreground writeback."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import numpy as np

from sim.run_adaptive_gdsf import EXP1, FORMAL, POLICIES, VAL, gate, read, run_v5_byte_simulation
from sim.run_safe_reuse import resources
from sim.safe_reuse import ReusePolicy


class AdaptiveByteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle, _ = resources()
        cls.first = cls.bundle.get_stream(VAL)[0]
        cls.update = cls.bundle.get_updates(VAL)[0]
        cls.lock = read(FORMAL / "v5_budget_lock.json")
        cls.gate = gate(read(EXP1 / "lock.json"))

    def play(self, policy, reuse, second="订单", sim=.95, offsets=(0, 60), event=None):
        start = datetime(2024, 5, 15, tzinfo=timezone.utc)

        def ts(t):
            return (start + timedelta(seconds=t)).strftime("%Y-%m-%dT%H:%M:%SZ")

        q1 = "2024-04-01 至 2024-04-30 期间，订单的净金额合计是多少？"
        q2 = q1.replace("订单", second).replace("合计", "一共") if second else q1
        rows = [dict(self.first, req_id=str(i), domain="sales", timestamp=ts(t),
                     query_text=q2 if i else q1) for i, t in enumerate(offsets)]
        updates = [] if event is None else [
            dict(self.update, domain=event, doc_id="unrelated", timestamp=ts(1),
                 changed_chunk_ids=["unrelated#p01"])]
        e1, e2 = np.eye(2, 512, dtype=np.float32)
        trace, calls = [], {}
        with patch.object(self.bundle, "get_stream", return_value=rows), \
             patch.object(self.bundle, "get_updates", return_value=updates), \
             patch.dict(self.bundle.emb_map, {q1: e1, q2: sim*e1+(1-sim**2)**.5*e2}):
            r = run_v5_byte_simulation(self.bundle, stream_name=VAL, policy=policy, budget_lock=self.lock,
                                       reuse_policy=reuse, outcomes=trace, call_trace=calls,
                                       enable_shadow_audit=False)
        self.assertEqual(len(calls), r["calls"]["resp_llm_calls"])
        return [x[1] for x in trace]

    def test_prior_and_subject_veto_all_schedulers(self):
        for p in POLICIES:
            with self.subTest(p=p):
                self.assertEqual(self.play(p, None)[-1], "miss")
                self.assertEqual(self.play(p, self.gate)[-1], "semantic")
                self.assertEqual(self.play(p, self.gate, "退款", .995)[-1], "miss")
                self.assertEqual(self.play(p, self.gate, sim=.90)[-1], "miss")

    def test_expiration_filters_exact_and_semantic_and_does_not_renew(self):
        policy = ReusePolicy(True, budget=.5, daily_counts=(("sales", 24),))
        for p in ("fixed_gdsf_avoided", "unified_gdsf_avoided", "unified_lru_v5"):
            self.assertEqual(self.play(p, policy, None, offsets=(0, 3600, 3601, 3700)),
                             ["miss", "exact", "miss", "exact"])
            self.assertEqual(self.play(p, policy, event="sales")[-1], "miss")
            self.assertEqual(self.play(p, policy, event="finance")[-1], "semantic")

    def test_lock_drift_fails_closed(self):
        meta = read(EXP1 / "lock.json")
        meta["selected"]["adaptive"] = 2.5
        with self.assertRaises(ValueError):
            gate(meta)
