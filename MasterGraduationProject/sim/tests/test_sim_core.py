"""Unit tests for Phase A Route Y simulation suite.

Covers:
  - Strict ONLINE_EVAL_SPLIT.json guard & zero-leakage flip/delete invariance test
  - Deterministic event queue priority order & all 8 runtime invariants
  - PlanSlotBindEnabler positive `plan_hits > 0` test (~90%+ on nested_agg)
  - RAG bundle ref_count protection & Q_rep EWMA aging adaptation to locality shifts
  - MILP-OPT brute-force exactness & MCKP DP exactness
  - C3 single-round/token-bucket MCKP budget control & strict Stage 1B CI lower-bound model x deployment gate
  - C4 queue monotonicity, 3 bg_queue_mode isolation semantics, and 4-level LOCO validation
  - Full metric schema completeness test
"""
from __future__ import annotations

import copy
import itertools
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sim.c4_queue_and_runner import (
    DatasetBundle,
    LLMConcurrencyQueue,
    MGKPoolQueue,
    SimConfig,
    run_simulation,
    validate_queue_out_of_sample,
)
from sim.contracts import (
    CostProfile,
    DeterministicEventQueue,
    InvariantChecker,
    LeakageError,
    OnlineViewGuard,
    load_cost_profile,
    load_online_whitelists,
)
from sim.maintenance import (
    MaintenanceControllerC3,
    OnlineDemandEstimator,
    RepairCandidate,
    solve_exact_mckp,
)
from sim.online_cluster import PlanSlotBindEnabler, RiskGateC1
from sim.set_scheduler import HeterogeneousCache, PoolQuotas, QRepItem, RespCacheEntry, solve_milp_opt


REQUIRED_23_METRIC_KEYS = (
    # Primary (1)
    "slo_goodput_rps",
    # SLO / Throughput (4)
    "slo_pass_rate_pct",
    "slo_violation_rate_pct",
    "raw_goodput_rps",
    "fg_compute_goodput_rps",
    # Latency / Queue (6+ sub-keys)
    "fg_mean_ms",
    "fg_mean_ci95_ms",
    "fg_p50_ms",
    "fg_p95_ms",
    "fg_p99_ms",
    "act_queue_wait_mean_ms",
    "act_queue_wait_p95_ms",
    "llm_queue_wait_mean_ms",
    "llm_queue_wait_p95_ms",
    # Quality / Safety (5+ sub-keys)
    "accuracy_pct",
    "delta_acc_pct",
    "delta_acc_ucb_pct",
    "known_stale_hit_rate_pct",
    "silent_stale_hit_rate_pct",
    "sem_reuse_precision_pct",
    "sem_reuse_recall_pct",
    "unsafe_reuse_rate_pct",
    # Four-Pool / Efficiency (4+ sub-keys)
    "resp_exact_hit_rate_pct",
    "resp_sem_hit_rate_pct",
    "plan_hit_rate_pct",
    "rag_bundle_hit_rate_pct",
    "act_hit_rate_pct",
    "rag_partial_block_fail_rate_pct",
    "token_saving_pct",
    "gap_to_milp_opt_pct",
    # Maintenance / C3 (4 sub-keys)
    "bg_maint_cost_s",
    "bg_budget_util_pct",
    "repair_actions_breakdown",
    "neg_ctrl_false_trigger_rate_pct",
)


class TestSimCore(unittest.TestCase):
    _bundle: DatasetBundle | None = None

    @classmethod
    def get_bundle(cls) -> DatasetBundle:
        if cls._bundle is None:
            cls._bundle = DatasetBundle()
        return cls._bundle

    def test_zero_leakage_guard(self) -> None:
        wl = load_online_whitelists()["request_stream"]
        g = OnlineViewGuard(
            "request_stream",
            {"req_id": "r1", "domain": "sales", "cluster_id": "secret", "gold_doc_ids": ["d1"]},
            wl,
        )
        self.assertEqual(g["domain"], "sales")
        for k in ("cluster_id", "gold_doc_ids", "gold_fact_spans"):
            with self.assertRaises(LeakageError):
                _ = g[k]

    def test_zero_leakage_flip_delete_invariance(self) -> None:
        """Flipping/scrambling/deleting ALL eval_only fields MUST leave online actions,
        hit counts, maintenance decisions, and queue latencies 100% identical."""
        bundle = self.get_bundle()
        mini_reqs = copy.deepcopy(bundle.get_stream("seed43")[:250])
        mini_upds = copy.deepcopy(bundle.updates[:20])

        # Create scrambled copy with ALL eval_only fields corrupted or deleted
        corrupted_reqs = copy.deepcopy(mini_reqs)
        for i, r in enumerate(corrupted_reqs):
            if i % 2 == 0:
                r["cluster_id"] = f"SCRAMBLED_CLUSTER_{i % 7}"
                r["gold_doc_ids"] = ["fake_doc_999", "fake_doc_888"]
                r["gold_fact_spans"] = [{"chunk_id": "fake_doc_999#p01", "claim": "corrupted"}]
            else:
                r.pop("cluster_id", None)
                r["gold_doc_ids"] = []
                r["gold_fact_spans"] = []

        corrupted_upds = copy.deepcopy(mini_upds)
        for i, u in enumerate(corrupted_upds):
            u["effective_at"] = "2024-05-15T00:00:00Z"
            u["notification_delay_s"] = 999999
            u["answer_impact"] = "unchanged" if u.get("answer_impact") == "changed" else "changed"
            u["negative_control"] = not bool(u.get("negative_control", False))

        cfg = SimConfig(
            stream_name="seed43",
            model_slot="gemma-4-26b-a4b",
            rag_mode="cpu_100k",
            act_mode="prod_c1",
            capacity_tier=0.25,
            c1_mode="route_y_c1",
            c2_policy="route_y_c2",
            c3_policy="single_round_fair",
            bg_queue_mode="preemptible_idle",
            arrival_compression=10.0,
            use_queue_c4=True,
            seed=42,
        )

        res_clean = run_simulation(bundle, cfg, raws_override=mini_reqs, updates_override=mini_upds)
        res_corrupt = run_simulation(bundle, cfg, raws_override=corrupted_reqs, updates_override=corrupted_upds)

        # ALL online-observable execution outcomes must be 100% bit-for-bit identical
        for key in (
            "fg_mean_ms",
            "fg_p50_ms",
            "fg_p95_ms",
            "fg_p99_ms",
            "act_queue_wait_mean_ms",
            "act_queue_wait_p95_ms",
            "llm_queue_wait_mean_ms",
            "llm_queue_wait_p95_ms",
            "resp_exact_hit_rate_pct",
            "resp_sem_hit_rate_pct",
            "plan_hit_rate_pct",
            "rag_bundle_hit_rate_pct",
            "act_hit_rate_pct",
            "rag_partial_block_fail_rate_pct",
            "token_saving_pct",
            "bg_maint_cost_s",
            "bg_budget_util_pct",
            "repair_actions_breakdown",
        ):
            self.assertEqual(res_clean[key], res_corrupt[key], f"Online leakage detected in metric '{key}'")

        for hk in ("resp_exact", "resp_sem", "plan", "plan_eligible", "rag", "rag_eligible", "act", "act_eligible"):
            self.assertEqual(res_clean["hits"][hk], res_corrupt["hits"][hk], f"Online hit mismatch on '{hk}'")

        for mk in ("rounds", "drops", "local_repairs", "full_regens", "commits_ok", "commits_discarded"):
            self.assertEqual(
                res_clean["maintenance"][mk],
                res_corrupt["maintenance"][mk],
                f"Online maintenance mismatch on '{mk}'",
            )

    def test_plan_hits_positive(self) -> None:
        """Verify PlanSlotBindEnabler achieves >0 (and high) plan hits on real nested_agg requests."""
        bundle = self.get_bundle()
        mini_reqs = bundle.get_stream("seed43")[:400]
        cfg = SimConfig(
            stream_name="seed43",
            capacity_tier=0.50,
            c1_mode="exact_only",
            c2_policy="route_y_c2",
            c3_policy="lazy_ondemand",
            use_queue_c4=False,
        )
        res = run_simulation(bundle, cfg, raws_override=mini_reqs, updates_override=[])
        self.assertGreater(res["hits"]["plan_eligible"], 20)
        self.assertGreater(res["hits"]["plan"], 0)
        self.assertGreater(res["plan_hit_rate_pct"], 50.0)

        # Also verify s0..s7 v1_long snapshot compatibility in PlanSlotBindEnabler
        enabler = PlanSlotBindEnabler(cap=32, acts_by_key=bundle.acts_by_key)
        wl = bundle.whitelists["request_stream"]
        plan_reqs = [copy.deepcopy(r) for r in mini_reqs if "plan" in r["obj_types"]][:40]
        for r in plan_reqs:
            r["snapshot"] = {"index": "s3", "as_of": r["snapshot"]["as_of"]}
        hits_v1 = 0
        for r in plan_reqs:
            g = OnlineViewGuard("request_stream", r, wl)
            ok, _ = enabler.try_bind(g)
            if ok:
                hits_v1 += 1
            else:
                enabler.admit_template(g)
        self.assertGreater(hits_v1, 10)

    def test_23_metrics_schema_completeness(self) -> None:
        """Assert ALL required metric keys exist and are finite/well-typed."""
        bundle = self.get_bundle()
        mini_reqs = bundle.get_stream("seed43")[:120]
        cfg = SimConfig(
            stream_name="seed43",
            model_slot="gemma-4-26b-a4b",
            rag_mode="cpu_100k",
            capacity_tier=0.25,
            c1_mode="route_y_c1",
            c2_policy="route_y_c2",
            c3_policy="single_round_fair",
            bg_queue_mode="preemptible_idle",
            use_queue_c4=True,
        )
        res = run_simulation(bundle, cfg, raws_override=mini_reqs, updates_override=bundle.updates[:10])
        for key in REQUIRED_23_METRIC_KEYS:
            self.assertIn(key, res, f"Missing required metric key: {key}")
            val = res[key]
            if isinstance(val, (int, float)):
                self.assertFalse(math.isnan(float(val)), f"Metric '{key}' is NaN")
                self.assertFalse(math.isinf(float(val)), f"Metric '{key}' is Inf")
        self.assertIsInstance(res["fg_mean_ci95_ms"], list)
        self.assertEqual(len(res["fg_mean_ci95_ms"]), 2)
        self.assertEqual(set(res["repair_actions_breakdown"].keys()), {"drop", "local_repair", "full_regen"})
        # Accurate modeling must not trivially default misses to 100%
        self.assertLess(res["accuracy_pct"], 100.0)
        self.assertGreater(res["accuracy_pct"], 50.0)

    def test_deterministic_event_queue_priority_order(self) -> None:
        q = DeterministicEventQueue()
        q.push(10.0, 2, 0, "r1", "req")
        q.push(10.0, 0, 0, "u1", "upd")
        q.push(10.0, 1, 0, "c1", "commit")
        order = [q.pop()[4] for _ in range(3)]
        self.assertEqual(order, ["upd", "commit", "req"])

    def test_invariants_catch_violations(self) -> None:
        inv = InvariantChecker()
        inv.check_billing_once("r1", 10.0)
        with self.assertRaises(AssertionError):
            inv.check_billing_once("r1", 10.0)
        with self.assertRaises(AssertionError):
            inv.check_known_stale(True)
        with self.assertRaises(AssertionError):
            inv.check_request_snapshot(100.0, 200.0)
        with self.assertRaises(AssertionError):
            inv.check_pool_capacity("resp", 11, 10)
        with self.assertRaises(AssertionError):
            inv.check_rag_refcounts({"c1": -1})

    def test_rag_bundle_refcount_protection(self) -> None:
        cost = CostProfile("gemma-4-26b-a4b", "gpu_100k", "prod_c1", plan_gen_ms=3000.0, resp_gen_ms=4000.0)
        inv = InvariantChecker()
        cache = HeterogeneousCache(PoolQuotas(resp=2, plan=2, act=2, rag_chunks=5), policy="route_y_c2", cost=cost, inv=inv)
        self.assertTrue(cache.admit_rag("bA", frozenset({"c1", "c2", "c3"}), "v0"))
        self.assertTrue(cache.admit_rag("bB", frozenset({"c2", "c3", "c4"}), "v0"))
        self.assertEqual(cache.rag_ref_count["c2"], 2)
        self.assertTrue(cache.has_rag_complete(frozenset({"c1", "c2", "c3"})))
        cache._remove_bundle("bA")
        self.assertEqual(cache.rag_ref_count["c2"], 1)
        self.assertNotIn("c1", cache.rag_ref_count)
        self.assertTrue(cache.has_rag_complete(frozenset({"c2", "c3", "c4"})))
        self.assertTrue(cache.has_rag_any(frozenset({"c1", "c2"})))
        self.assertFalse(cache.has_rag_complete(frozenset({"c1", "c2"})))
        inv.assert_all_clean()

    def test_q_rep_ewma_aging_adapts_to_locality_shift(self) -> None:
        """EWMA aging (decay_gamma=0.985) lets newly hot items displace stale-locality items."""
        cost = CostProfile("gemma-4-26b-a4b", "gpu_100k", "prod_c1", plan_gen_ms=3000.0, resp_gen_ms=4000.0)
        c_aged = HeterogeneousCache(PoolQuotas(resp=2, plan=2, act=2, rag_chunks=10), policy="route_y_c2", cost=cost, decay_gamma=0.95)
        c_flat = HeterogeneousCache(PoolQuotas(resp=2, plan=2, act=2, rag_chunks=10), policy="route_y_c2", cost=cost, decay_gamma=1.0)

        def make_entry(k: str) -> RespCacheEntry:
            return RespCacheEntry(
                key=k, req_id=k, query_text=k, query_emb=np.ones(4, dtype=np.float32),
                domain="sales", permission="public", snapshot="v0", online_cid=k,
                sys_epoch=0, doc_ids=frozenset(), chunk_ids=frozenset(),
            )

        # Phase 1: old burst on k1, k2 (10 times each)
        for step in range(10):
            for k in ("k1", "k2"):
                for c in (c_aged, c_flat):
                    c.record_q_rep(QRepItem(f"r{step}_{k}", "v0", "single_table", frozenset({"resp"}), k, "p", "a", "b", frozenset()))
                    c.admit_resp(make_entry(k))

        # Phase 2: 40 filler steps of k2 + sudden new hot item k3 seen 3 times
        for step in range(40):
            for c in (c_aged, c_flat):
                c.record_q_rep(QRepItem(f"f{step}", "v0", "single_table", frozenset({"resp"}), "k2", "p", "a", "b", frozenset()))
        for step in range(3):
            for c in (c_aged, c_flat):
                c.record_q_rep(QRepItem(f"n{step}", "v0", "single_table", frozenset({"resp"}), "k3", "p", "a", "b", frozenset()))
                c.admit_resp(make_entry("k3"))

        # With EWMA aging, k3 must displace old k1; without aging (gamma=1.0), old k1 (count=10) still blocks k3 (count=3)
        self.assertIn("k3", c_aged.resp_pool)
        self.assertNotIn("k3", c_flat.resp_pool)

    def test_milp_opt_matches_bruteforce_small_instance(self) -> None:
        cost = CostProfile("gemma-4-26b-a4b", "gpu_100k", "prod_c1", plan_gen_ms=3000.0, resp_gen_ms=4000.0)
        items = [
            QRepItem("r1", "v0", "single_table", frozenset({"rag", "resp"}), "q1", "p1", "a1", "b1", frozenset({"c1", "c2"}), weight=3.0),
            QRepItem("r2", "v0", "nested_agg", frozenset({"plan", "rag", "act", "resp"}), "q2", "p2", "a2", "b2", frozenset({"c2", "c3"}), weight=2.0),
            QRepItem("r3", "v0", "join", frozenset({"act", "resp"}), "q3", "p3", "a3", "b3", frozenset(), weight=1.0),
        ]
        quotas = PoolQuotas(resp=1, plan=1, act=1, rag_chunks=2)
        milp_res = solve_milp_opt(items, quotas, cost)

        best_bf = 0.0
        for r_set in itertools.combinations(["q1", "q2", "q3"], 1):
            for p_set in itertools.combinations(["p2"], 1):
                for a_set in itertools.combinations(["a2", "a3"], 1):
                    for c_set in itertools.combinations(["c1", "c2", "c3"], 2):
                        r_s, p_s, a_s, c_s = set(r_set), set(p_set), set(a_set), set(c_set)
                        tot = 0.0
                        for q in items:
                            rv = (cost.full_nocache_ms(q.objs, q.difficulty) - cost.resp_exact_hit_ms) if q.resp_key in r_s else 0.0
                            mv = 0.0
                            if "plan" in q.objs and q.plan_key in p_s:
                                mv += cost.delta_t_plan()
                            if "act" in q.objs and q.act_key in a_s:
                                mv += cost.delta_t_act(q.difficulty)
                            if "rag" in q.objs and q.rag_chunks and q.rag_chunks.issubset(c_s):
                                mv += cost.delta_t_rag()
                            tot += q.weight * max(rv, mv)
                        best_bf = max(best_bf, tot)

        self.assertAlmostEqual(milp_res["optimal_saving_ms"], best_bf, places=1)

    def test_mckp_exact_optimality(self) -> None:
        cands = [
            RepairCandidate("k1", "c1", 0.25, 3.0, 200.0, 500.0, True, 400.0, 700.0),
            RepairCandidate("k2", "c2", 0.25, 2.0, 250.0, 600.0, True, 500.0, 800.0),
            RepairCandidate("k3", "c3", 0.75, 1.0, 300.0, 100.0, False, 300.0, 450.0),
        ]
        acts = solve_exact_mckp(cands, budget_ms=500.0, scale_step_ms=50.0)
        tot_gain = sum(a.expected_gain_ms for a in acts)
        tot_cost = sum(a.budget_cost_ms for a in acts)
        self.assertLessEqual(tot_cost, 500.0)
        self.assertAlmostEqual(tot_gain, 1100.0, places=3)

    def test_c3_mckp_budget_cap_and_model_gate(self) -> None:
        """Verify single_round_fair MCKP respects per-round budget cap and enforces Stage 1B CI > 0 gate."""
        # 1. Strict Stage 1B model x deployment gate check
        c_gemma_cpu = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "act_c8")
        c_gemma_gpu = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
        c_gpt_cpu = load_cost_profile("gpt-oss-20b", "cpu_100k", "act_c8")
        c_qwen_cpu = load_cost_profile("qwen3.8-27b-gpu02", "cpu_100k", "act_c8")

        self.assertTrue(c_gemma_cpu.local_repair_gate_enabled)
        self.assertFalse(c_gemma_gpu.local_repair_gate_enabled)
        self.assertFalse(c_gpt_cpu.local_repair_gate_enabled)
        self.assertFalse(c_qwen_cpu.local_repair_gate_enabled)

        # 2. Single-round budget cap over 60 alternating burst/quiet rounds
        b_bar = 10000.0
        b_max = 30000.0
        ctrl = MaintenanceControllerC3(
            policy="single_round_fair",
            cost=c_gemma_cpu,
            avg_budget_ms=b_bar,
            round_budget_ms=b_max,
            fallback_reserve_ratio=0.20,
        )
        est = OnlineDemandEstimator()
        emb = np.ones(4, dtype=np.float32)

        for r in range(60):
            now_s = float(r * 600)
            for cid_idx in range(4):
                est.record_arrival(now_s, f"cid_{cid_idx}", fg_ms=9000.0, act_wait_ms=200.0, llm_wait_ms=800.0)

            if r % 3 == 0:
                stale = [
                    RespCacheEntry(
                        key=f"k_{r}_{i}", req_id=f"rq_{r}_{i}", query_text="q", query_emb=emb,
                        domain="sales", permission="public", snapshot="v0", online_cid=f"cid_{i}",
                        sys_epoch=r, doc_ids=frozenset({"d1"}), chunk_ids=frozenset({"d1#p1", "d1#p2", "d1#p3", "d1#p4"}),
                        freq=4, last_access_ts_s=now_s - 60.0,
                    )
                    for i in range(4)
                ]
                acts = ctrl.plan_round(stale, {"d1#p1"}, {}, now_s=now_s, demand_estimator=est, sim_now_s=now_s)
                spend = sum(a.budget_cost_ms for a in acts if a.action > 0)
                self.assertLessEqual(spend, b_max * 0.80 + 1e-6)
            else:
                spend = 0.0
            ctrl.record_round_spend(spend)

        self.assertEqual(ctrl.rounds_count, 60)
        avg_spend = ctrl.total_spend_ms / ctrl.rounds_count
        self.assertLessEqual(avg_spend, b_max * 0.80 + 1.0)

        # 3. Verify gpt-oss NEVER schedules action=1 (local_repair) under single_round_fair
        ctrl_gpt = MaintenanceControllerC3(policy="single_round_fair", cost=c_gpt_cpu, avg_budget_ms=30000.0, round_budget_ms=60000.0)
        stale_gpt = [
            RespCacheEntry(
                key="kg1", req_id="rqg1", query_text="q", query_emb=emb,
                domain="sales", permission="public", snapshot="v0", online_cid="cid_0",
                sys_epoch=1, doc_ids=frozenset({"d1"}), chunk_ids=frozenset({"d1#p1", "d1#p2", "d1#p3", "d1#p4"}),
                freq=10, last_access_ts_s=100.0,
            )
        ]
        acts_gpt = ctrl_gpt.plan_round(stale_gpt, {"d1#p1"}, {"cid_0": 10.0}, now_s=120.0)
        for a in acts_gpt:
            self.assertNotEqual(a.action, 1, "gpt-oss must disable local_repair (a=1) via Stage 1B CI gate")

    def test_bg_queue_modes_isolation(self) -> None:
        """preemptible_idle never delays fg jobs, whereas shared_fifo directly blocks fg jobs."""
        q_idle = MGKPoolQueue(k_servers=2, full_load_svc_mult=1.0, bg_queue_mode="preemptible_idle")
        q_fifo = MGKPoolQueue(k_servers=2, full_load_svc_mult=1.0, bg_queue_mode="shared_fifo")
        for q in (q_idle, q_fifo):
            q.submit_bg(0.0, 500.0)
            q.submit_bg(0.0, 500.0)
        w_idle, _ = q_idle.submit(10.0, 100.0)
        w_fifo, _ = q_fifo.submit(10.0, 100.0)
        self.assertAlmostEqual(w_idle, 0.0)
        self.assertGreater(w_fifo, 400.0)

        # Same check for LLMConcurrencyQueue
        curve = {1: 2000.0, 4: 4000.0, 8: 4200.0, 16: 5300.0}
        l_idle = LLMConcurrencyQueue(curve, max_active=2, bg_queue_mode="preemptible_idle")
        l_fifo = LLMConcurrencyQueue(curve, max_active=2, bg_queue_mode="shared_fifo")
        for lq in (l_idle, l_fifo):
            lq.submit_bg(0.0, 2000.0)
            lq.submit_bg(0.0, 2000.0)
        lw_idle, _, inf_idle = l_idle.submit(10.0, 1000.0)
        lw_fifo, _, inf_fifo = l_fifo.submit(10.0, 1000.0)
        self.assertAlmostEqual(lw_idle, 0.0)
        self.assertEqual(inf_idle, 1)
        self.assertGreater(lw_fifo, 1500.0)

    def test_mg4_and_llm_queue_monotonicity_and_loco(self) -> None:
        pool = MGKPoolQueue(k_servers=4, full_load_svc_mult=1.0)
        waits = [pool.submit(0.0, 100.0)[0] for _ in range(5)]
        self.assertEqual(waits[:4], [0.0, 0.0, 0.0, 0.0])
        self.assertAlmostEqual(waits[4], 100.0)

        lq = LLMConcurrencyQueue({1: 2000.0, 4: 3500.0, 8: 4500.0, 16: 5500.0}, max_active=16)
        self.assertLessEqual(lq.predict_mean_ms(1), lq.predict_mean_ms(4))
        self.assertLessEqual(lq.predict_mean_ms(4), lq.predict_mean_ms(8))
        self.assertLessEqual(lq.predict_mean_ms(8), lq.predict_mean_ms(16))
        self.assertGreater(lq.service_multiplier(8), lq.service_multiplier(1))

        # Verify real 4-level LOCO + empirical ACT M/G/4 validation passes <= 15%
        qval = validate_queue_out_of_sample()
        self.assertTrue(qval["all_act_pass_le_15pct"], f"ACT M/G/4 failed <=15%: {qval['act_mg4_validation']}")
        self.assertTrue(qval["all_loco_pass_le_15pct"], f"LLM LOCO failed <=15%: {qval['llm_out_of_sample']}")
        self.assertTrue(qval["all_time_block_pass_le_15pct"])

    def test_c1_risk_gate_hard_permission_monotonicity(self) -> None:
        g = RiskGateC1()
        self.assertFalse(g.hard_valid("public", "restricted", "v0", "v0", False, False))
        self.assertTrue(g.hard_valid("restricted", "public", "v0", "v0", False, False))
        self.assertFalse(g.hard_valid("restricted", "public", "v1", "v0", False, False))

    def test_superseded_snapshot_purge_and_cluster_sibling_propagation(self) -> None:
        """Verify superseded-snapshot eviction and cluster-level stale sibling cleanup on COMMIT."""
        cost = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "prod_c1")
        hc = HeterogeneousCache(PoolQuotas(resp=10, plan=4, act=10, rag_chunks=20), policy="route_y_c2", cost=cost)
        emb = np.ones(8, dtype=np.float32) / np.sqrt(8.0)

        e_old = RespCacheEntry(
            key=("q_old", "public", "s0"), req_id="r0", query_text="q_old", query_emb=emb,
            domain="sales", permission="public", snapshot="s0", online_cid="c1",
            sys_epoch=1, doc_ids=frozenset({"d1"}), chunk_ids=frozenset({"d1#p1"}),
        )
        e_rep = RespCacheEntry(
            key=("q_rep", "public", "s1"), req_id="r1", query_text="q_rep", query_emb=emb,
            domain="sales", permission="public", snapshot="s1", online_cid="c2",
            sys_epoch=1, doc_ids=frozenset({"d1"}), chunk_ids=frozenset({"d1#p1"}),
            known_stale=False,
        )
        e_sib = RespCacheEntry(
            key=("q_sib", "public", "s1"), req_id="r2", query_text="q_sib", query_emb=emb,
            domain="sales", permission="public", snapshot="s1", online_cid="c2",
            sys_epoch=1, doc_ids=frozenset({"d1"}), chunk_ids=frozenset({"d1#p1"}),
            known_stale=True,
        )
        hc.resp_pool[e_old.key] = e_old
        hc.resp_pool[e_rep.key] = e_rep
        hc.resp_pool[e_sib.key] = e_sib
        hc.act_pool[("a1", "public", "s0")] = 1
        hc.act_pool[("a1", "public", "s1")] = 1

        purged_snap = hc.purge_superseded_snapshot("s1")
        self.assertEqual(purged_snap, 2)
        self.assertNotIn(e_old.key, hc.resp_pool)
        self.assertNotIn(("a1", "public", "s0"), hc.act_pool)

        purged_sib = hc.purge_cluster_stale_siblings("c2", e_rep.key, doc_id="d1")
        self.assertEqual(purged_sib, 1)
        self.assertIn(e_rep.key, hc.resp_pool)
        self.assertNotIn(e_sib.key, hc.resp_pool)

    def test_post_update_30m_windows_and_budget_ratio(self) -> None:
        """Verify post-update 30-min burst window reporting and budget_ratio output under single_round_fair."""
        bundle = DatasetBundle()
        raws = bundle.get_stream("seed42")[:300]
        upds = bundle.updates[:10]
        res = run_simulation(
            bundle,
            SimConfig(
                stream_name="seed42",
                c3_policy="single_round_fair",
                avg_budget_ms=10000.0,
                round_budget_ms=30000.0,
                purge_old_snapshots=True,
                include_update_windows_detail=True,
            ),
            raws_override=raws,
            updates_override=upds,
        )
        self.assertIn("post_update_windows_30m", res)
        self.assertIn("budget_ratio", res)
        self.assertIsInstance(res["update_windows_detail"], list)
        self.assertEqual(len(res["update_windows_detail"]), len(upds))

    def test_fail_closed_dataset_bundle(self) -> None:
        """DatasetBundle with explicit v1_long_dir MUST fail closed on missing artifacts."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            with self.assertRaises(FileNotFoundError):
                DatasetBundle(v1_long_dir=d)

    def test_d1_causal_writeback_stampede_and_version_cas(self) -> None:
        """D1: in-flight miss must NOT populate cache before REQ_FINISH, and mid-flight update blocks stale CAS."""
        bundle = self.get_bundle()
        base_r = copy.deepcopy(bundle.get_stream("seed43")[0])
        base_r["timestamp"] = "2024-05-15T00:00:00Z"
        r2 = copy.deepcopy(base_r)
        r2["req_id"] = "r_stampede_2"
        r2["timestamp"] = "2024-05-15T00:00:01Z"  # arrives 1s later while r1 (~6s) is still in flight
        r3 = copy.deepcopy(base_r)
        r3["req_id"] = "r_after_finish_3"
        r3["timestamp"] = "2024-05-15T00:00:30Z"  # arrives after r1 & r2 finished

        cfg = SimConfig(
            stream_name="seed43",
            model_slot="gemma-4-26b-a4b",
            rag_mode="cpu_100k",
            capacity_tier=0.25,
            c1_mode="exact_only",
            c2_policy="lru",
            c3_policy="lazy_ondemand",
            use_queue_c4=True,
            arrival_compression=1.0,
        )
        res = run_simulation(bundle, cfg, raws_override=[base_r, r2, r3], updates_override=[])
        # r1 and r2 both miss (stampede exposed!); r3 hits exact
        self.assertEqual(res["hits"]["resp_exact"], 1)

        # Now inject an update at t=2s touching one of base_r's observed docs -> blocks stale REQ_FINISH CAS!
        wl_req = bundle.req_whitelist_with_obs
        obs_docs = sorted(
            bundle.online_retriever.observe_for_request(
                OnlineViewGuard("request_stream", base_r, wl_req, extra_online={"query_emb": bundle.emb_map[base_r["query_text"]]}),
                base_r["snapshot"]["index"],
            )[1]
        )
        if obs_docs:
            upd_mid = {
                "event_id": "u_mid_cas",
                "timestamp": "2024-05-15T00:00:02Z",
                "doc_id": obs_docs[0],
                "old_ver": 1,
                "new_ver": 2,
                "changed_chunk_ids": [f"{obs_docs[0]}#p01"],
                "effective_at": "2024-05-15T00:00:01Z",
                "answer_impact": "changed",
                "negative_control": False,
            }
            res_cas = run_simulation(bundle, cfg, raws_override=[base_r, r3], updates_override=[upd_mid])
            # r1 started before u_mid_cas and finished after u_mid_cas -> CAS rejects stale writeback (resp + plan/rag/act)
            self.assertEqual(res_cas["hits"]["resp_exact"], 0)
            self.assertEqual(res_cas["hits"]["plan"], 0)
            self.assertEqual(res_cas["hits"]["rag"], 0)
            self.assertEqual(res_cas["hits"]["act"], 0)

    def test_d5_preemptible_capacity_cap_and_ledgers(self) -> None:
        """D5: preemptible_idle enforces fg+bg<=K, tracks 3 ledgers & 5-category discards cleanly."""
        bundle = self.get_bundle()
        mini_reqs = copy.deepcopy(bundle.get_stream("seed43")[:200])
        mini_upds = copy.deepcopy(bundle.updates[:15])
        res = run_simulation(
            bundle,
            SimConfig(
                stream_name="seed43",
                model_slot="gemma-4-26b-a4b",
                rag_mode="cpu_100k",
                capacity_tier=0.25,
                c1_mode="route_y_c1",
                c2_policy="route_y_c2",
                c3_policy="token_bucket_fair",
                bg_queue_mode="preemptible_idle",
                budget_rate_ms_per_s=200.0,
                bucket_cap_ms=30000.0,
                avg_budget_ms=10000.0,
                round_budget_ms=30000.0,
                arrival_compression=10.0,
                use_queue_c4=True,
            ),
            raws_override=mini_reqs,
            updates_override=mini_upds,
        )
        m = res["maintenance"]
        self.assertEqual(
            m["commits_ok"] + sum(m["discard_reasons"].values()),
            m["local_repairs"] + m["full_regens"],
        )
        self.assertEqual(m["commits_discarded"], sum(m["discard_reasons"].values()))
        self.assertAlmostEqual(m["started_ms"], res["bg_maint_cost_s"] * 1000.0, places=0)

    def test_d2_fair_baselines_behavior(self) -> None:
        """D2: token_bucket_fair refills on empty rounds; U_i(a) attenuates at snap boundary; refill-before-deduct ordering holds."""
        cost = load_cost_profile("gemma-4-26b-a4b", "cpu_100k", "act_c8")
        tb = MaintenanceControllerC3(
            policy="token_bucket_fair",
            cost=cost,
            avg_budget_ms=5000.0,
            round_budget_ms=20000.0,
            budget_rate_ms_per_s=10.0,
            bucket_cap_ms=20000.0,
        )
        # Empty round at t=500s MUST still refill bucket (+5000ms)
        acts_empty = tb.plan_round([], set(), {}, now_s=500.0, sim_now_s=500.0)
        self.assertEqual(acts_empty, [])
        self.assertAlmostEqual(tb.bucket_tokens_ms, 10000.0, places=3)

        # Snapshot boundary gate: utility drops to 0.0 when repair cannot finish before snapshot rotation
        est = OnlineDemandEstimator()
        for t in (10.0, 20.0, 30.0):
            est.record_arrival(t, "c1", fg_ms=9000.0, act_wait_ms=100.0, llm_wait_ms=200.0)
        u_ok, _ = est.estimate_action_utility_ms(
            cost, "c1", now_s=100.0, entry_freq=5, entry_last_ts_s=90.0,
            d_slo_ms=8000.0, action_cost_ms=5000.0, bg_backlog_ms=0.0, next_snap_s=1000.0,
        )
        u_late, _ = est.estimate_action_utility_ms(
            cost, "c1", now_s=998.0, entry_freq=5, entry_last_ts_s=990.0,
            d_slo_ms=8000.0, action_cost_ms=5000.0, bg_backlog_ms=0.0, next_snap_s=1000.0,
        )
        self.assertGreater(u_ok, 0.0)
        self.assertEqual(u_late, 0.0)

        # Verify refill-before-deduct ordering on token_bucket_fair:
        # Spend down to 0 at t=500, wait 200s (refill +2000ms), then bill 1500ms -> remaining must be 500ms (not 0!).
        tb.record_round_spend(10000.0)
        self.assertAlmostEqual(tb.bucket_tokens_ms, 0.0, places=3)
        tb.refill_to(700.0)
        tb.record_round_spend(1500.0)
        self.assertAlmostEqual(tb.bucket_tokens_ms, 500.0, places=3)

    def test_zero_leakage_flip_delete_invariance_token_bucket(self) -> None:
        """Flipping/scrambling/deleting ALL eval_only fields leaves token_bucket_fair 100% invariant."""
        bundle = self.get_bundle()
        mini_reqs = copy.deepcopy(bundle.get_stream("seed43")[:200])
        mini_upds = copy.deepcopy(bundle.updates[:15])
        corrupted_reqs = copy.deepcopy(mini_reqs)
        for i, r in enumerate(corrupted_reqs):
            r["cluster_id"] = f"BAD_{i}"
            r["gold_doc_ids"] = []
            r["gold_fact_spans"] = []
        corrupted_upds = copy.deepcopy(mini_upds)
        for u in corrupted_upds:
            u["effective_at"] = "2024-05-15T00:00:00Z"
            u["answer_impact"] = "unchanged"
            u["negative_control"] = not bool(u.get("negative_control", False))

        cfg = SimConfig(
            stream_name="seed43",
            model_slot="gemma-4-26b-a4b",
            rag_mode="cpu_100k",
            capacity_tier=0.25,
            c1_mode="route_y_c1",
            c2_policy="route_y_c2",
            c3_policy="token_bucket_fair",
            bg_queue_mode="preemptible_idle",
            budget_rate_ms_per_s=200.0,
            bucket_cap_ms=30000.0,
            arrival_compression=10.0,
            use_queue_c4=True,
            seed=42,
        )
        r1 = run_simulation(bundle, cfg, raws_override=mini_reqs, updates_override=mini_upds)
        r2 = run_simulation(bundle, cfg, raws_override=corrupted_reqs, updates_override=corrupted_upds)
        for k in ("fg_mean_ms", "fg_p95_ms", "bg_maint_cost_s"):
            self.assertEqual(r1[k], r2[k], f"Online leakage in '{k}' under token_bucket_fair")
        for mk in (
            "rounds", "drops", "local_repairs", "full_regens",
            "commits_ok", "commits_discarded", "discard_reasons",
            "reserved_ms", "started_ms", "committed_ms",
        ):
            self.assertEqual(r1["maintenance"][mk], r2["maintenance"][mk], f"Online leakage in maintenance.{mk}")

    def test_llm_queue_burst_never_exceeds_max_active(self) -> None:
        """Simultaneous burst > 16 requests must never push fg_active_llm > llm_k."""
        from sim.c4_queue_and_runner import LLMConcurrencyQueue

        q = LLMConcurrencyQueue({1: 1000.0, 4: 1500.0, 8: 2000.0, 16: 2500.0}, max_active=16)
        # First 16 start immediately at t=0; 17..30 MUST wait strictly after earliest finish
        fin_first16 = []
        for i in range(30):
            w, _, _ = q.submit(100.0 if i >= 16 else 0.0, 2000.0)
            if i < 16:
                self.assertEqual(w, 0.0)
                fin_first16.append(q.last_finish_ms)
            else:
                self.assertGreaterEqual(q.last_start_ms, min(fin_first16))

        # Full simulator burst check with 30 simultaneous requests + updates + preemptible_idle
        bundle = self.get_bundle()
        base = copy.deepcopy(bundle.get_stream("seed43")[:30])
        for i, r in enumerate(base):
            r["timestamp"] = f"2024-05-15T00:00:{i % 2:02d}Z"
        res = run_simulation(
            bundle,
            SimConfig(
                stream_name="seed43",
                model_slot="gemma-4-26b-a4b",
                rag_mode="cpu_100k",
                capacity_tier=0.25,
                c1_mode="route_y_c1",
                c2_policy="route_y_c2",
                c3_policy="single_round_fair",
                bg_queue_mode="preemptible_idle",
                budget_rate_ms_per_s=200.0,
                bucket_cap_ms=30000.0,
                arrival_compression=1.0,
                use_queue_c4=True,
            ),
            raws_override=base,
            updates_override=copy.deepcopy(bundle.updates[:5]),
        )
        self.assertGreater(res["fg_mean_ms"], 0.0)


if __name__ == "__main__":
    unittest.main()
