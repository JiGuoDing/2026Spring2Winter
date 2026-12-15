"""Unit tests for Fifth-Draft Exp 1 lightweight feedback & Exp 2 unified byte scheduler."""
from __future__ import annotations

import unittest

from sim.contracts import OnlineViewGuard, load_cost_profile
from sim.online_cluster import RiskGateC1, verify_lightweight_subject_consistency
from sim.set_scheduler import RespCacheEntry
from sim.unified_byte_scheduler import (
    ByteCacheItem,
    QRepByteItem,
    UnifiedByteCache,
    estimate_chunk_bytes,
    estimate_rag_bundle_meta_bytes,
)
import numpy as np


class TestV5Experiments(unittest.TestCase):
    def test_lightweight_subject_consistency_ignores_plan_and_act_and_skips_empty(self) -> None:
        wl = frozenset({"req_id", "query_text", "domain", "permission", "snapshot", "timestamp", "plan_id", "act_key"})
        q1 = OnlineViewGuard(
            "req",
            {
                "req_id": "r1",
                "query_text": "2024-04-01 至 2024-04-30 期间，订单的净金额合计是多少？",
                "domain": "sales",
                "permission": "staff",
                "snapshot": {"index": "s0", "as_of": "2024-05-15T00:00:00Z"},
                "timestamp": "2024-05-15T01:00:00Z",
                "plan_id": "plan_A",
                "act_key": "act_A",
            },
            wl,
        )
        # Same subject term, DIFFERENT plan_id/act_key -> MUST still return True!
        self.assertTrue(
            verify_lightweight_subject_consistency(
                q1, "2024-04-01 至 2024-04-30 期间，订单的净金额一共多少？", "sales"
            )
        )
        # Different subject term -> False
        self.assertFalse(
            verify_lightweight_subject_consistency(
                q1, "2024-04-01 至 2024-04-30 期间，退款的净金额合计是多少？", "sales"
            )
        )
        # Empty subject terms on either side -> None (undecidable, skip)
        self.assertIsNone(
            verify_lightweight_subject_consistency(
                q1, "请给出本月业务总结。", "sales"
            )
        )

    def test_structure_only_and_lightweight_feedback_gate_modes(self) -> None:
        wl = frozenset({"req_id", "query_text", "domain", "permission", "snapshot", "timestamp", "query_emb"})
        vec = np.ones(512, dtype=np.float32)
        vec /= np.linalg.norm(vec)
        req = OnlineViewGuard(
            "req",
            {
                "req_id": "r1",
                "query_text": "2024-04-01 至 2024-04-30 期间，订单的净金额合计是多少？",
                "domain": "sales",
                "permission": "staff",
                "snapshot": {"index": "s0", "as_of": "2024-05-15T00:00:00Z"},
                "timestamp": "2024-05-15T01:00:00Z",
                "query_emb": vec,
            },
            wl,
        )
        cand_q = "2024-04-01 至 2024-04-30 期间，订单的净金额合计多少？"

        g_struct = RiskGateC1(mode="structure_only_v5", sim_threshold=0.88, route_y_min_sim=0.92)
        allowed_s, risk_s = g_struct.allow_semantic_reuse(
            req, "c0", 0.921, 0, 5000.0, candidate_query_text=cand_q, candidate_domain="sales"
        )
        self.assertTrue(allowed_s)
        self.assertEqual(risk_s, 0.0)

        g_lw = RiskGateC1(mode="lightweight_feedback_v5", sim_threshold=0.88, route_y_min_sim=0.92, risk_budget=0.03)
        # At sim=0.921 with 0 feedback, high prior risk should reject while structure_only allows
        allowed_lw_0, _ = g_lw.allow_semantic_reuse(
            req, "c0", 0.921, 0, 5000.0, candidate_query_text=cand_q, candidate_domain="sales"
        )
        self.assertFalse(allowed_lw_0)
        self.assertFalse(g_lw.eval_prior_only_allowed(0.921, 5000.0))

        # After sufficient consistent completion-time feedback, UCB drops below 0.03 -> flips reject to allow
        for _ in range(120):
            g_lw.record_feedback("sales", "c0", 0, True)
        allowed_lw_after, _ = g_lw.allow_semantic_reuse(
            req, "c0", 0.921, 0, 5000.0, candidate_query_text=cand_q, candidate_domain="sales"
        )
        self.assertTrue(allowed_lw_after)

    def test_unified_byte_cache_shared_chunks_and_budget_and_pclean(self) -> None:
        cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_mysql_pg")
        c1, c2, c3 = "doc1#p01", "doc2#p01", "doc3#p01"
        cmap = {c1: 1000, c2: 1000, c3: 1000}
        b1 = frozenset({c1, c2})
        b2 = frozenset({c2, c3})
        meta_b = estimate_rag_bundle_meta_bytes(b1)
        # Budget enough for 3 unique chunks (3000) + 2 bundle metas (2*meta_b), NOT 4 chunks
        budget = 3000 + 2 * meta_b
        cache = UnifiedByteCache(
            budget_bytes=budget,
            policy="unified_path_full_v5",
            cost=cost,
            chunk_byte_map=cmap,
        )
        # Record Q_rep & arrival rates
        for bkey, bchunks in [("b1", b1), ("b2", b2)]:
            cache.record_rate_request(("rag", bkey), 10.0)
            cache.record_rate_request(("rag", bkey), 20.0)
            cache.record_q_rep(
                QRepByteItem(
                    req_id=f"q_{bkey}", snapshot="s0", difficulty="join",
                    objs=frozenset({"rag", "resp"}),
                    resp_uid=("resp", bkey), plan_uid=None,
                    rag_uid=("rag", bkey), rag_chunks=bchunks, act_uid=None, ts_s=20.0,
                )
            )
        it1 = ByteCacheItem(uid=("rag", "b1"), obj_type="rag", key="b1", size_bytes=meta_b, snapshot="s0", rag_chunks=b1)
        it2 = ByteCacheItem(uid=("rag", "b2"), obj_type="rag", key="b2", size_bytes=meta_b, snapshot="s0", rag_chunks=b2)
        self.assertTrue(cache.admit_or_replace(it1, 20.0))
        self.assertTrue(cache.admit_or_replace(it2, 21.0))
        # Shared c2 only billed once -> total_bytes == 3000 + 2*meta_b
        self.assertEqual(cache.total_bytes, budget)
        self.assertEqual(cache.chunk_ref_count[c2], 2)

        # Removing b1 frees c1 (1000) + meta_b, keeps c2 alive because b2 still holds ref_count=1
        cache._remove_item_raw(("rag", "b1"))
        self.assertEqual(cache.chunk_ref_count[c2], 1)
        self.assertEqual(cache.total_bytes, 2000 + meta_b)

        # Transactional rollback: high-value item already resident, zero-rate low-value item MUST rollback
        low_item = ByteCacheItem(uid=("act", "low"), obj_type="act", key="low", size_bytes=1500, snapshot="s0")
        ok = cache.admit_or_replace(low_item, 22.0)
        self.assertFalse(ok)
        self.assertGreater(cache.trial_rollbacks_total, 0)
        self.assertIn(("rag", "b2"), cache.items)
        self.assertLessEqual(cache.total_bytes, cache.budget_bytes)

        # Verify P_clean toggle strictly distinguishes unified_path_full_v5 vs unified_path_no_pclean_v5
        cache.record_confirmed_invalidation("u1", ("rag", "b2"), 25.0)
        _, p_full = cache._rates_and_pclean(("rag", "b2"), 26.0, use_pclean=True)
        _, p_nop = cache._rates_and_pclean(("rag", "b2"), 26.0, use_pclean=False)
        self.assertLess(p_full, 1.0)
        self.assertEqual(p_nop, 1.0)

    def test_dependency_pclean_dedup_and_qrep_time_window(self) -> None:
        cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_mysql_pg")
        c1, c2 = "doc1#p01", "doc1#p02"
        cmap = {c1: 1000, c2: 1000}
        b = frozenset({c1, c2})
        meta_b = estimate_rag_bundle_meta_bytes(b)
        cache = UnifiedByteCache(
            budget_bytes=20000,
            policy="unified_path_full_v5",
            cost=cost,
            chunk_byte_map=cmap,
            rate_window_s=3600.0,
        )
        # Single update event affecting BOTH c1 and c2 must only count ONCE for P_clean(e),
        # even when queried well past rate_window_s (full observable horizon T_obs denominator)
        cache.on_update_event("upd_multi", "doc1", {c1, c2}, ts_s=100.0)
        uid = ("rag", "b_multi")
        it = ByteCacheItem(uid=uid, obj_type="rag", key="b_multi", size_bytes=meta_b, snapshot="s0", rag_chunks=b)
        cache.record_rate_request(uid, 4200.0)
        cache.record_rate_request(uid, 4300.0)
        lam, p_multi = cache._rates_and_pclean(uid, 4500.0, use_pclean=True, item=it)
        # T_obs = 4500 - 100 = 4400 > 3600 -> lam = 2/3600, mu = 1/4400 -> P_clean = (2/3600) / (2/3600 + 1/4400)
        exp_lam = 2.0 / 3600.0
        exp_mu = 1.0 / 4400.0
        self.assertAlmostEqual(lam, exp_lam, places=9)
        self.assertAlmostEqual(p_multi, exp_lam / (exp_lam + exp_mu), places=6)

        # Arrival-observed P_safe: miss at arrival (resp_miss_at_arrival=True) must NOT be retroactively shadowed
        # by subsequent resp writeback, while arrival hit (resp_miss_at_arrival=False) IS shadowed when resp is resident
        r_uid = ("resp", "rk_shared")
        a_uid = ("act", "ak_shared")
        cache.record_q_rep(
            QRepByteItem(
                req_id="miss_q", snapshot="s0", difficulty="join", objs=frozenset({"act", "resp"}),
                resp_uid=r_uid, plan_uid=None, rag_uid=None, rag_chunks=frozenset(),
                act_uid=a_uid, ts_s=4500.0, resp_miss_at_arrival=True,
            )
        )
        # Active resp_uid present in cache.items
        r_entry = RespCacheEntry(
            key="rk_shared", req_id="miss_q", query_text="q", query_emb=np.ones(512, dtype=np.float32),
            domain="sales", permission="staff", snapshot="s0", online_cid="c0", sys_epoch=0,
            doc_ids=frozenset(), chunk_ids=frozenset(), plan_id="p", act_key="ak_shared", store_seq=1,
        )
        cache._add_item_raw(ByteCacheItem(uid=r_uid, obj_type="resp", key="rk_shared", size_bytes=2000, snapshot="s0", resp_entry=r_entry))
        g_miss, _ = cache._marginal_gain_G(a_uid, "act", frozenset(), is_present=False, mode="path")
        self.assertGreater(g_miss, 0.0)

        # Replace with hit_at_arrival sample -> shadowed to 0.0 while resp is active
        cache._q_rep.clear()
        cache._inv_uid.clear()
        cache.record_q_rep(
            QRepByteItem(
                req_id="hit_q", snapshot="s0", difficulty="join", objs=frozenset({"act", "resp"}),
                resp_uid=r_uid, plan_uid=None, rag_uid=None, rag_chunks=frozenset(),
                act_uid=a_uid, ts_s=4510.0, resp_miss_at_arrival=False,
            )
        )
        g_hit, _ = cache._marginal_gain_G(a_uid, "act", frozenset(), is_present=False, mode="path")
        self.assertEqual(g_hit, 0.0)

        # Q_rep entries older than rate_window_s are evicted when a newer item arrives
        cache.record_q_rep(
            QRepByteItem(
                req_id="new_q", snapshot="s0", difficulty="join", objs=frozenset({"act", "resp"}),
                resp_uid=("resp", "r_new"), plan_uid=None, rag_uid=None, rag_chunks=frozenset(),
                act_uid=("act", "a_new"), ts_s=9000.0,
            )
        )
        self.assertEqual(len(cache._q_rep), 1)
        self.assertEqual(cache._q_rep[0].req_id, "new_q")
        # Both independent and path return 0.0 gain when no Q_rep exists
        self.assertEqual(cache._marginal_gain_G(("act", "ak_shared"), "act", frozenset(), is_present=False, mode="independent"), (0.0, 0))
        self.assertEqual(cache._marginal_gain_G(("act", "ak_shared"), "act", frozenset(), is_present=False, mode="path"), (0.0, 0))

    def test_rag_tuple_chunk_invalidation_pclean_and_cross_bundle_gain(self) -> None:
        cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
        tc1 = ("doc9#p01", "s0")
        tc2 = ("doc9#p02", "s0")
        b_tup = frozenset({tc1, tc2})
        b_sub = frozenset({tc1})
        meta_a = estimate_rag_bundle_meta_bytes(b_tup)
        cache = UnifiedByteCache(budget_bytes=50000, policy="unified_path_full_v5", cost=cost)
        cache.record_rate_request(("rag", (b_tup, "s0")), 100.0)
        cache.record_q_rep(
            QRepByteItem(
                req_id="q_sub", snapshot="s0", difficulty="join", objs=frozenset({"rag", "resp"}),
                resp_uid=("resp", "r_sub"), plan_uid=None,
                rag_uid=("rag", (b_sub, "s0")), rag_chunks=b_sub, act_uid=None,
                ts_s=110.0, resp_miss_at_arrival=True,
            )
        )
        it_a = ByteCacheItem(
            uid=("rag", (b_tup, "s0")), obj_type="rag", key=(b_tup, "s0"),
            size_bytes=meta_a, snapshot="s0", rag_chunks=b_tup,
        )
        self.assertTrue(cache.admit_or_replace(it_a, 110.0))
        # Cross-bundle gain: bundle A ({tc1, tc2}) MUST have >0 gain from q_sub ({tc1})!
        g_cross, rv_cross = cache._marginal_gain_G(
            ("rag", (b_tup, "s0")), "rag", b_tup, is_present=True, mode="path"
        )
        self.assertGreater(g_cross, 0.0)
        self.assertGreaterEqual(rv_cross, 1)

        # Tuple-keyed RAG bundle MUST be removed when on_update_event passes string chunk ID "doc9#p01"
        out = cache.on_update_event("u_tup", "doc9", {"doc9#p01"}, ts_s=200.0)
        self.assertEqual(out["stale_rag_removed"], 1)
        self.assertEqual(cache.stale_rag_removed_total, 1)
        self.assertFalse(cache.has_rag_complete(b_sub))

        # Re-admit on new snapshot and check P_clean < 1.0 via chunk_base_id lookup
        cache.record_rate_request(("rag", (b_tup, "s1")), 250.0)
        _, p_clean = cache._rates_and_pclean(("rag", (b_tup, "s1")), 260.0, use_pclean=True, item=it_a)
        self.assertLess(p_clean, 1.0)

    def test_rollback_restores_resp_pool_order_generation_and_committed_count(self) -> None:
        cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
        e1 = RespCacheEntry(
            key="k1", req_id="r1", query_text="q1", query_emb=np.ones(512, dtype=np.float32),
            domain="sales", permission="staff", snapshot="s0", online_cid="c1", sys_epoch=0,
            doc_ids=frozenset(), chunk_ids=frozenset(), plan_id="p1", act_key="a1", store_seq=1,
        )
        e2 = RespCacheEntry(
            key="k2", req_id="r2", query_text="q2", query_emb=np.ones(512, dtype=np.float32),
            domain="sales", permission="staff", snapshot="s0", online_cid="c2", sys_epoch=0,
            doc_ids=frozenset(), chunk_ids=frozenset(), plan_id="p2", act_key="a2", store_seq=2,
        )
        cache = UnifiedByteCache(budget_bytes=2200, policy="unified_path_full_v5", cost=cost, enable_shadow_audit=True)
        cache.record_rate_request(("resp", "k1"), 10.0)
        cache.record_rate_request(("resp", "k1"), 20.0)
        cache.record_rate_request(("resp", "k2"), 10.0)
        cache.record_rate_request(("resp", "k2"), 20.0)
        for uid, k, e in [(("resp", "k1"), "k1", e1), (("resp", "k2"), "k2", e2)]:
            cache.record_q_rep(
                QRepByteItem(
                    req_id=e.req_id, snapshot="s0", difficulty="join", objs=frozenset({"resp"}),
                    resp_uid=uid, plan_uid=None, rag_uid=None, rag_chunks=frozenset(), act_uid=None, ts_s=20.0,
                )
            )
            self.assertTrue(cache.admit_or_replace(ByteCacheItem(uid=uid, obj_type="resp", key=k, size_bytes=1000, snapshot="s0", resp_entry=e), 20.0))

        order_before = list(cache.resp_pool.keys())
        gens_before = {uid: it.generation for uid, it in cache.items.items()}
        gen_ctr_before = cache._gen_counter

        # Zero-rate low-value item forces trial eviction then rollback
        ok = cache.admit_or_replace(ByteCacheItem(uid=("act", "low"), obj_type="act", key="low", size_bytes=1000, snapshot="s0"), 25.0)
        self.assertFalse(ok)
        self.assertEqual(cache.trial_rollbacks_total, 1)
        self.assertEqual(cache.committed_eviction_steps_total, 0)
        self.assertGreater(cache.eviction_steps_total, 0)
        self.assertEqual(list(cache.resp_pool.keys()), order_before)
        self.assertEqual({uid: it.generation for uid, it in cache.items.items()}, gens_before)
        self.assertEqual(cache._gen_counter, gen_ctr_before)

    def test_shadow_audit_toggle_invariance(self) -> None:
        cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
        def _run_seq(shadow_on: bool) -> tuple[set[tuple[str, str]], int, int, int]:
            c = UnifiedByteCache(budget_bytes=2500, policy="unified_path_full_v5", cost=cost, enable_shadow_audit=shadow_on)
            for i, obj_t, sz in [(1, "act", 1000), (2, "act", 1000), (3, "resp", 1200), (4, "plan", 900)]:
                uid = (obj_t, f"k{i}")
                c.record_rate_request(uid, 10.0 * i)
                c.record_q_rep(
                    QRepByteItem(
                        req_id=f"q{i}", snapshot="s0", difficulty="join", objs=frozenset({obj_t}),
                        resp_uid=uid if obj_t == "resp" else ("resp", f"r{i}"),
                        plan_uid=uid if obj_t == "plan" else None,
                        rag_uid=None, rag_chunks=frozenset(),
                        act_uid=uid if obj_t == "act" else None, ts_s=10.0 * i,
                        resp_miss_at_arrival=True,
                    )
                )
                c.admit_or_replace(ByteCacheItem(uid=uid, obj_type=obj_t, key=f"k{i}", size_bytes=sz, snapshot="s0"), 10.0 * i)
            return set(c.items.keys()), c.total_bytes, c.committed_eviction_steps_total, c.trial_rollbacks_total

        self.assertEqual(_run_seq(True), _run_seq(False))

        # Deterministic clock: both trial & committed shadow-audit bookkeeping MUST enter shadow_dt_s, never mgmt_overhead_ms_total
        from unittest.mock import patch

        class _ClockDict(dict):
            def __init__(self, tick_fn, *a, **kw):
                super().__init__(*a, **kw)
                self._tick_fn = tick_fn

            def __getitem__(self, k):
                if str(k).startswith("committed_"):
                    self._tick_fn(0.001)
                return super().__getitem__(k)

            def __setitem__(self, k, v):
                if str(k).startswith("committed_"):
                    self._tick_fn(0.001)
                return super().__setitem__(k, v)

        def _run_clocked(shadow_on: bool) -> tuple[float, float]:
            now = [0.0]

            def _tick(dt: float = 0.0) -> None:
                now[0] += dt

            with patch("sim.unified_byte_scheduler.time.perf_counter", side_effect=lambda: now[0]):
                c = UnifiedByteCache(budget_bytes=2200, policy="unified_path_full_v5", cost=cost, enable_shadow_audit=shadow_on)
                c.shadow_audit = _ClockDict(_tick, c.shadow_audit)
                for i, sz in [(1, 1000), (2, 1000), (3, 1200)]:
                    uid = ("act", f"ck{i}")
                    n_rates = 5 if i == 3 else 1
                    for _ in range(n_rates):
                        c.record_rate_request(uid, 10.0 * i)
                    c.record_q_rep(
                        QRepByteItem(
                            req_id=f"cq{i}", snapshot="s0", difficulty="join", objs=frozenset({"act"}),
                            resp_uid=("resp", f"cr{i}"), plan_uid=None, rag_uid=None, rag_chunks=frozenset(),
                            act_uid=uid, ts_s=10.0 * i, resp_miss_at_arrival=True,
                        )
                    )
                    c.admit_or_replace(ByteCacheItem(uid=uid, obj_type="act", key=f"ck{i}", size_bytes=sz, snapshot="s0"), 10.0 * i)
                self.assertGreater(c.committed_eviction_steps_total, 0)
                return round(c.mgmt_overhead_ms_total, 4), round(c.shadow_audit_overhead_ms_total, 4)

        mgmt_on, shadow_on = _run_clocked(True)
        mgmt_off, shadow_off = _run_clocked(False)
        self.assertEqual(mgmt_on, mgmt_off)
        self.assertGreater(shadow_on, 0.0)
        self.assertEqual(shadow_off, 0.0)

    def test_auditor_rejects_corrupted_fixtures(self) -> None:
        import csv
        import hashlib
        import json
        import shutil
        import tempfile
        from pathlib import Path
        from sim import audit_v5_ch1_consistency as aud

        # 0. Layer 0 & Layer 1 negative tests: fail-closed provenance & corrupted 28/30 calibration -> AuditError
        from unittest.mock import patch
        import dataset.costs.measure_repair_v2_sql_injected as mr2
        orig_is_file = Path.is_file

        def _hide_prov(self_p: Path) -> bool:
            if self_p.name == "repair_v2_rescored_provenance.json":
                return False
            return orig_is_file(self_p)

        with patch.object(Path, "is_file", _hide_prov):
            with self.assertRaises(FileNotFoundError):
                mr2.verify_and_export_rescore_provenance(write_provenance=False)

        with tempfile.TemporaryDirectory() as td1:
            td1_p = Path(td1)
            r2_dir = td1_p / "dataset" / "costs" / "repair_v2"
            r2_dir.mkdir(parents=True)
            shutil.copyfile("dataset/costs/repair_v2/repair_v2_summary.json", r2_dir / "repair_v2_summary.json")
            shutil.copyfile("dataset/costs/repair_v2/repair_v2_gemma-4-26b-a4b.jsonl", r2_dir / "repair_v2_gemma-4-26b-a4b.jsonl")
            bad_prov = json.loads(Path("dataset/costs/repair_v2/repair_v2_rescored_provenance.json").read_text(encoding="utf-8"))
            bad_prov["models"]["gemma-4-26b-a4b"]["new_changed_full_pass"] = 28
            (r2_dir / "repair_v2_rescored_provenance.json").write_text(json.dumps(bad_prov), encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_l1:
                aud.audit_layer1_calibration(td1_p)
            self.assertIn("29/30", str(ctx_l1.exception))

        # 1. Duplicate feedback & cross-calibration mixing in Exp 1 CSV
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_csv = Path("sim/results/v5_ch1/exp1_table1_1.csv")
            src_rep = Path("sim/results/v5_ch1/summary_report.json")
            if src_csv.is_file() and src_rep.is_file():
                with src_csv.open("r", encoding="utf-8") as f:
                    rows = list(csv.DictReader(f))
                # Bad A: inflate feedback_skipped on lightweight row -> fails conservation
                bad_rows = [dict(r) for r in rows]
                for r in bad_rows:
                    if r["strategy"] == "v5_lightweight_feedback":
                        r["feedback_skipped"] = str(int(r["feedback_skipped"]) + 5)
                        break
                with (td_p / "exp1_table1_1.csv").open("w", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(bad_rows[0].keys()))
                    w.writeheader()
                    w.writerows(bad_rows)
                shutil.copyfile(src_rep, td_p / "summary_report.json")
                with self.assertRaises(aud.AuditError):
                    aud.audit_layer2_exp1(Path("."), results_dir=td_p)

                # Bad B: legacy 0.70 calibration mixed into CSV
                bad_rows2 = [dict(r) for r in rows]
                bad_rows2[0]["calibration_full_gold_pct"] = "70.0"
                with (td_p / "exp1_table1_1.csv").open("w", encoding="utf-8", newline="") as f:
                    w = csv.DictWriter(f, fieldnames=list(bad_rows2[0].keys()))
                    w.writeheader()
                    w.writerows(bad_rows2)
                with self.assertRaises(aud.AuditError):
                    aud.audit_layer2_exp1(Path("."), results_dir=td_p)

        # 2. Layer 3 negative test: stale_rag_removed_total == 0 -> AuditError
        with tempfile.TemporaryDirectory() as td3:
            td3_p = Path(td3)
            lock_obj = {
                "budget_bytes": 1000,
                "fixed_pool_quotas_bytes": {"resp": 500, "plan": 100, "rag": 300, "act": 100},
            }
            (td3_p / "v5_budget_lock.json").write_text(json.dumps(lock_obj), encoding="utf-8")
            (td3_p / "exp2_decision_audit.json").write_text("{}", encoding="utf-8")
            pols = ["fixed_quota_path_v5", "unified_independent_v5", "unified_lru_v5", "unified_path_no_pclean_v5", "unified_path_full_v5"]
            bad_e2 = []
            for p in pols:
                for st in ("v1_test_4", "v1_test_5", "v1_test_6"):
                    bad_e2.append({
                        "policy": p, "stream": st, "budget_bytes": 1000, "peak_total_bytes": 900,
                        "final_resp_bytes": 400, "final_plan_bytes": 100, "final_rag_bytes": 300, "final_act_bytes": 100,
                        "final_total_bytes": 900, "known_stale_hit_rate_pct": 0.0,
                        "stale_rag_removed_total": 0 if p == "unified_path_full_v5" else 5,
                        "shadow_audit_overhead_ms_total": 1.0, "fg_mean_ms": 1000.0, "fg_p95_ms": 2000.0,
                        "accuracy_pct": 90.0, "mgmt_overhead_ms_total": 10.0, "committed_eviction_steps": 1,
                        "eviction_steps": 1, "plan_llm_calls": 1, "rag_calls": 1, "act_calls": 1, "resp_llm_calls": 1,
                    })
            with (td3_p / "exp2_summary.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(bad_e2[0].keys()))
                w.writeheader()
                w.writerows(bad_e2)
            with self.assertRaises(aud.AuditError):
                aud.audit_layer3_exp2(Path("."), results_dir=td3_p)

        # 3. Layer 4 negative tests: standard even median vs upper vals[27] & failed tie rejection
        self.assertEqual(aud._std_median([aud._dec(10), aud._dec(20), aud._dec(30), aud._dec(40)]), aud._dec(25))
        # Strict 1-to-1 RAG check: one RAG result containing two docs MUST NOT cover two steps
        fake_rag_ok, _, cov_bad, _ = aud._strict_one_to_one_score(
            {"s1": {"result_hash": "h", "rows_hash": "r"}},
            {"only": ["doc_a", "doc_b"]},
            {"truth_target": [{"step_id": "s1", "result_hash": "h", "rows": []}], "expected_doc_hits_target": {"st1": ["doc_a"], "st2": ["doc_b"]}},
        )
        self.assertFalse(fake_rag_ok)
        self.assertEqual(cov_bad, 1)

        with tempfile.TemporaryDirectory() as td4:
            import sys
            from decimal import Decimal
            td4_p = Path(td4)
            live_d = td4_p / "live"
            short_d = td4_p / "short"
            live_d.mkdir()
            short_d.mkdir()
            exp_dir = Path("dataset/darp_eval/exp3_multiscene")
            if str(exp_dir) not in sys.path:
                sys.path.insert(0, str(exp_dir))
            import project_prod_latency as ppl  # type: ignore

            evs = [f"E{i:02d}" for i in range(1, 19)]
            arms = ["Full-Reexec", "DepGraph-Base", "DARP"]
            ev_full = {e: json.loads((exp_dir / "events" / f"{e}.json").read_text(encoding="utf-8")) for e in evs}
            p3 = ppl.load_p3_components(Path("dataset/costs/deployment_profiles.json"))

            def _write_clean_l4(fail_e06: bool = False) -> tuple[list[dict], list[dict]]:
                l_recs = []
                for e in evs:
                    truth = ev_full[e]["eval_only"]["truth_target"]
                    exp_rag = ev_full[e]["eval_only"]["expected_doc_hits_target"]
                    sql_sum = {t["step_id"]: {"result_hash": t["result_hash"], "rows_hash": aud._sha256_json(t["rows"])} for t in truth}
                    rag_docs = {k: list(v) for k, v in exp_rag.items()}
                    for a in arms:
                        for rd in (1, 2, 3):
                            fe6 = fail_e06 and (e == "E06" and rd == 1)
                            cur_sql = dict(list(sql_sum.items())[:-1]) if fe6 else sql_sum
                            l_recs.append({
                                "event_id": e, "task_id": ev_full[e]["online_visible"]["task_id"],
                                "arm": a, "round": rd, "total_calls": 1, "rag_calls": 1, "sql_calls": 0,
                                "sql_step_summaries": cur_sql, "rag_step_doc_ids": rag_docs,
                                "quality_pass": not fe6,
                                "sql_matched": (len(truth) - 1) if fe6 else len(truth), "rag_covered": len(exp_rag),
                                "wall_ms": 1000.0, "local_rag_ms": 1.0, "local_sql_ms": 1.0,
                                "index_build_ms": 1.0, "update_handling_ms": 0.1, "dependency_bytes": 100,
                            })
                (live_d / "runs.jsonl").write_text("\n".join(json.dumps(x) for x in l_recs) + "\n", encoding="utf-8")
                with (live_d / "table1_2_summary.csv").open("w", encoding="utf-8", newline="") as f:
                    cols = ["event_id", "task_id", "structure", "impact", "full_pass_cnt", "base_pass_cnt", "darp_pass_cnt",
                            "full_med_calls", "base_med_calls", "darp_med_calls", "full_med_wall_ms", "base_med_wall_ms",
                            "darp_med_wall_ms", "paired_med_diff_ms", "tie_classification"]
                    w = csv.DictWriter(f, fieldnames=cols)
                    w.writeheader()
                    for e in evs:
                        pc = 2 if (fail_e06 and e == "E06") else 3
                        w.writerow({
                            "event_id": e, "task_id": ev_full[e]["online_visible"]["task_id"],
                            "structure": ev_full[e]["online_visible"]["structure_type"], "impact": ev_full[e]["eval_only"]["impact_type"],
                            "full_pass_cnt": pc, "base_pass_cnt": pc, "darp_pass_cnt": pc,
                            "full_med_calls": 1, "base_med_calls": 1, "darp_med_calls": 1,
                            "full_med_wall_ms": 1000.0, "base_med_wall_ms": 1000.0, "darp_med_wall_ms": 1000.0,
                            "paired_med_diff_ms": 0.0, "tie_classification": False if (fail_e06 and e == "E06") else True,
                        })
                ctrl_short = aud._recompute_controlled_short_specs(exp_dir)
                specs = json.loads((exp_dir / "short_streams.json").read_text(encoding="utf-8"))["streams"]
                comp_map = {"T1": "E01", "T2": "E04", "T5": "E13", "T6": "E16"}
                s_recs = []
                for sp in specs:
                    sid = sp["stream_id"]
                    se = sp["source_event"]
                    t_truth = ev_full[se]["eval_only"]["truth_target"]
                    t_sql = {t["step_id"]: {"result_hash": t["result_hash"], "rows_hash": aud._sha256_json(t["rows"])} for t in t_truth}
                    t_rag = {k: list(v) for k, v in ev_full[se]["eval_only"]["expected_doc_hits_target"].items()}
                    cev = comp_map[sp["competing_task"]]
                    c_truth = ev_full[cev]["eval_only"]["truth_v0"]
                    c_sql = {t["step_id"]: {"result_hash": t["result_hash"], "rows_hash": aud._sha256_json(t["rows"])} for t in c_truth}
                    for st in sp["strategies"]:
                        ct = ctrl_short[(sid, st)]
                        c_rag = {k: list(v) for k, v in ct["comp_base_rag_expected"].items()}
                        is_hit = ("competing::resp" in ct["retained_before_update"])
                        for rd in (1, 2, 3):
                            s_recs.append({
                                "stream_id": sid, "source_event": se, "competing_task": sp["competing_task"],
                                "round": rd, "retention_strategy": st, "scorer_version": "one_to_one_v3",
                                "competing_evidence_source": "pre_cache_v0_warmup" if is_hit else "base_v0_replay",
                                "budget_bytes": ct["budget_bytes"], "used_bytes": ct["used_bytes"],
                                "retained_before_update": ct["retained_before_update"], "valid_after_update": ct["valid_after_update"],
                                "cache_build_ms": 1.0, "retention_select_ms": 1.0, "update_handling_ms": 0.1,
                                "target_rag_calls": 1, "target_sql_calls": 0, "target_total_calls": 1,
                                "target_wall_ms": 100.0, "target_local_rag_ms": 1.0, "target_local_sql_ms": 1.0,
                                "target_quality_pass": True, "target_sql_matched": f"{len(t_truth)}/{len(t_truth)}",
                                "target_sql_step_summaries": t_sql, "target_rag_step_doc_ids": t_rag,
                                "competing_rag_calls": 0, "competing_sql_calls": 0, "competing_total_calls": 0,
                                "competing_wall_ms": 1.0 if is_hit else 51.0, "competing_llm_ms": 0.0 if is_hit else 50.0,
                                "competing_local_rag_ms": 0.0, "competing_local_sql_ms": 0.0,
                                "competing_resp_hit": is_hit,
                                "competing_quality_pass": True, "competing_sql_matched": f"{len(c_truth)}/{len(c_truth)}",
                                "competing_sql_step_summaries": c_sql, "competing_rag_step_doc_ids": c_rag,
                                "stream_total_calls": 1, "stream_total_wall_ms": 103.1 if is_hit else 153.1,
                            })
                (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in s_recs) + "\n", encoding="utf-8")
                with (short_d / "table1_3_short_streams.csv").open("w", encoding="utf-8", newline="") as f:
                    cols_s = ["stream_id", "source_event", "structure_type", "target_task", "competing_task", "budget_bytes", "same_retention",
                              "ind_target_med_calls", "path_target_med_calls", "ind_comp_med_calls", "path_comp_med_calls",
                              "ind_total_med_calls", "path_total_med_calls", "ind_med_wall_ms", "path_med_wall_ms", "ind_pass_cnt", "path_pass_cnt"]
                    ws = csv.DictWriter(f, fieldnames=cols_s)
                    ws.writeheader()
                    for sp in specs:
                        sid = sp["stream_id"]
                        b = next(x["budget_bytes"] for x in s_recs if x["stream_id"] == sid)
                        ind_w = next(x["stream_total_wall_ms"] for x in s_recs if x["stream_id"] == sid and x["retention_strategy"] == "unified_independent_value")
                        pat_w = next(x["stream_total_wall_ms"] for x in s_recs if x["stream_id"] == sid and x["retention_strategy"] == "unified_path_value")
                        ws.writerow({
                            "stream_id": sid, "source_event": sp["source_event"], "structure_type": sp["structure_type"],
                            "target_task": sp["target_task"], "competing_task": sp["competing_task"], "budget_bytes": b, "same_retention": "False",
                            "ind_target_med_calls": 1, "path_target_med_calls": 1, "ind_comp_med_calls": 0, "path_comp_med_calls": 0,
                            "ind_total_med_calls": 1, "path_total_med_calls": 1, "ind_med_wall_ms": ind_w, "path_med_wall_ms": pat_w,
                            "ind_pass_cnt": 3, "path_pass_cnt": 3,
                        })
                _, live_c = ppl.project_live_runs(live_d, p3)
                short_rows_p = ppl.project_short_streams(short_d, p3)
                (live_d / "canonical_exp3_summary.json").write_text(json.dumps({"live": live_c, "short_streams": short_rows_p}), encoding="utf-8")
                return l_recs, s_recs

            # Clean Layer 4 fixture MUST PASS!
            _, clean_s = _write_clean_l4(fail_e06=False)
            aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)

            # Mut 1: failed E06 marked as tie
            _write_clean_l4(fail_e06=True)
            with (live_d / "table1_2_summary.csv").open("r", encoding="utf-8") as f:
                srows = list(csv.DictReader(f))
            for sr in srows:
                if sr["event_id"] == "E06":
                    sr["tie_classification"] = "True"
            with (live_d / "table1_2_summary.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(srows[0].keys())); w.writeheader(); w.writerows(srows)
            with self.assertRaises(aud.AuditError) as ctx_tie:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("tie_classification=True", str(ctx_tie.exception))

            # Mut 2: wrong std median in canonical_exp3_summary.json
            _write_clean_l4(fail_e06=False)
            canon_bad = json.loads((live_d / "canonical_exp3_summary.json").read_text(encoding="utf-8"))
            canon_bad["live"]["overall_std_medians"]["DARP"]["wall_ms_std_median"] = 9999.0
            (live_d / "canonical_exp3_summary.json").write_text(json.dumps(canon_bad), encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_med:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("std median wall mismatch", str(ctx_med.exception))

            # Mut 3: live CSV base_pass_cnt corrupted
            _write_clean_l4(fail_e06=False)
            with (live_d / "table1_2_summary.csv").open("r", encoding="utf-8") as f:
                srows = list(csv.DictReader(f))
            srows[0]["base_pass_cnt"] = "2"
            with (live_d / "table1_2_summary.csv").open("w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=list(srows[0].keys())); w.writeheader(); w.writerows(srows)
            with self.assertRaises(aud.AuditError) as ctx_lpc:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("base_pass_cnt mismatch", str(ctx_lpc.exception))

            # Mut 4: non-base competing doc leakage
            _write_clean_l4(fail_e06=False)
            bad_s = json.loads(json.dumps(clean_s))
            first_rag_k = next(iter(bad_s[0]["competing_rag_step_doc_ids"]))
            bad_s[0]["competing_rag_step_doc_ids"][first_rag_k].append("doc_refund_supp_e01")
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_nbd:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("Non-base doc leakage", str(ctx_nbd.exception))

            # Mut 5: target short-stream evidence deleted
            bad_s = json.loads(json.dumps(clean_s))
            bad_s[0]["target_sql_step_summaries"] = {}
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_mte:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("Missing target step evidence", str(ctx_mte.exception))

            # Mut 6: cached competing hit quality/SQL corrupted (even when competing_resp_hit=True!)
            bad_s = json.loads(json.dumps(clean_s))
            hit_idx = next(i for i, x in enumerate(bad_s) if x["competing_resp_hit"])
            bad_s[hit_idx]["competing_sql_matched"] = "0/1"
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_chi:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("Competing truth_v0 SQL mismatch", str(ctx_chi.exception))

            # Mut 7: short-stream uniform +1 B budget drift
            bad_s = json.loads(json.dumps(clean_s))
            for x in bad_s:
                x["budget_bytes"] = int(x["budget_bytes"]) + 1
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_bdg:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("budget mismatch", str(ctx_bdg.exception))

            # Mut 8a/b/c: short-stream provenance metadata tampering (evidence source swapped, resp_hit flipped, field removed)
            bad_s = json.loads(json.dumps(clean_s))
            hit_idx = next(i for i, x in enumerate(bad_s) if x["competing_resp_hit"])
            bad_s[hit_idx]["competing_evidence_source"] = "base_v0_replay"
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_src:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("competing_evidence_source mismatch", str(ctx_src.exception))

            bad_s = json.loads(json.dumps(clean_s))
            bad_s[hit_idx]["competing_resp_hit"] = False
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_rhit:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("competing_resp_hit mismatch", str(ctx_rhit.exception))

            bad_s = json.loads(json.dumps(clean_s))
            for x in bad_s:
                x.pop("competing_evidence_source", None)
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_mis_src:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("competing_evidence_source mismatch", str(ctx_mis_src.exception))

            # Mut 8d/e/f: replay with 0.0 competing_llm_ms, cached hit with >0 llm_ms, cached hit with >0 competing calls
            rep_idx = next(i for i, x in enumerate(clean_s) if not x["competing_resp_hit"])
            bad_s = json.loads(json.dumps(clean_s))
            bad_s[rep_idx]["competing_llm_ms"] = 0.0
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_rep_llm:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("positive competing_llm_ms", str(ctx_rep_llm.exception))

            bad_s = json.loads(json.dumps(clean_s))
            bad_s[hit_idx]["competing_llm_ms"] = 5.0
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_hit_llm:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("0 calls and 0.0 llm_ms", str(ctx_hit_llm.exception))

            bad_s = json.loads(json.dumps(clean_s))
            bad_s[hit_idx]["competing_total_calls"] = 1
            bad_s[hit_idx]["stream_total_calls"] = int(bad_s[hit_idx]["stream_total_calls"]) + 1
            (short_d / "short_streams_runs.jsonl").write_text("\n".join(json.dumps(x) for x in bad_s) + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_hit_calls:
                aud.audit_layer4_exp3(Path("."), live_dir=live_d, short_dir=short_d)
            self.assertIn("0 calls and 0.0 llm_ms", str(ctx_hit_calls.exception))

        # 4. Layer 5 negative tests: surgical mutations reach exact intended assertions
        with tempfile.TemporaryDirectory() as td5:
            td5_p = Path(td5)
            (td5_p / "thesis" / "ch1").mkdir(parents=True)
            (td5_p / "design" / "research").mkdir(parents=True)
            (td5_p / "dataset" / "darp_eval" / "exp3_multiscene").mkdir(parents=True)
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text("合计 19,938 次语义放行\n", encoding="utf-8")
            (td5_p / "design" / "research" / "第五版第一章_实验设计_2026-12-11.md").write_text("<= 0.011%\n", encoding="utf-8")
            (td5_p / "SESSION_HANDOFF.md").write_text("92.444%\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_l5a:
                aud.audit_layer5_docs(td5_p, e1={"means": {}}, e2=None, e3=None)
            self.assertIn("Exp 1", str(ctx_l5a.exception))

            # Build complete clean Layer 5 fixture matching dummy e2 & e3
            e2_pols = ["fixed_quota_path_v5", "unified_independent_v5", "unified_lru_v5", "unified_path_no_pclean_v5", "unified_path_full_v5"]
            e2_syn = {
                "budget_lock": {"budget_bytes": 1000},
                "means": {p: {"fg_mean_ms": 100.0, "mgmt_overhead_ms": 1500.0 + idx, "shadow_overhead_ms": 200.0} for idx, p in enumerate(e2_pols)},
                "audit_pcts": {},
            }
            t12_rows = "\n".join(f"| ev{i} | s | 1 / 1 / 1 / 1 | 3 / 3 / 3 | 1 / 1 / 1 | 0.00 | 100 / 100 / 100 | 0.0% / 0.0% | ok |" for i in range(18))
            t12_rows += "\n| 全部 18 事件汇总 | s | — | 54 / 54 / 54 | 18 / 18 / 18 | 0 | 100 / 100 / 100 | 0.00% / 0.00% | ok |"
            t12_rows += "\n| 基本与动态共同通过 | s | — | 54 / 54 | 18 / 18 / 18 | 0 | 100 / 100 / 100 | 0.00% / 0.00% | ok |"
            t12_rows += "\n| 三组共同通过 | s | — | 54 / 54 / 54 | 18 / 18 / 18 | 0 | 100 / 100 / 100 | 0.00% / 0.00% | ok |"
            t13_rows = "\n".join(f"| ss{i} | 1000 | x | 1 (1+0) vs 1 (1+0) | 3 / 3 | 100.00 vs 100.00 | 100 -> 100 ms (0.00%) |" for i in range(4))
            clean_thesis = (
                "1,000 B 100.00 1,500.0 1,501.0 1,502.0 1,503.0 1,504.0 200.0 0.10 ms 100 B 1.000 ms 0.1000 ms\n"
                "| 事件 | 类型 | 受控 | 通过 | 调用 | 差 | P3 | pct | 归因 |\n|---|---|---|---|---|---|---|---|---|\n" + t12_rows + "\n\n"
                "| 短流场景 | 预算 | 留存 | 调用 | 通过 | 本地 | P3 |\n|---|---|---|---|---|---|---|\n" + t13_rows + "\n"
                "## 1.5 本章小结\n33.55%–41.06%，15/24。\n"
            )
            (td5_p / "README.md").write_text("去重工作集 25%（`1,000 B`）", encoding="utf-8")
            (td5_p / "design" / "research" / "第五版第一章_实验设计_2026-12-11.md").write_text("1,000 B\n15/24\n", encoding="utf-8")
            (td5_p / "dataset" / "darp_eval" / "exp3_multiscene" / "README.md").write_text("5 项引擎单测 | 5/5 单测通过", encoding="utf-8")
            # 26 dummy files for S-01..S-26
            (td5_p / "dummy.txt").write_bytes(b"ok")
            d_sha = hashlib.sha256(b"ok").hexdigest().upper()
            sha_tbl = "\n".join(f"| S-{i:02d} | [dummy](dummy.txt) | x | `{d_sha}` |" for i in range(1, 27))
            clean_handoff = "5 项引擎单测通过\n| 编号 | 产物或源码路径 | 定位与权威性 | 完整 SHA-256 |\n|---|---|---|---|\n" + sha_tbl + "\n"
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis, encoding="utf-8")
            (td5_p / "SESSION_HANDOFF.md").write_text(clean_handoff, encoding="utf-8")
            from decimal import Decimal
            e3_syn = {
                "live_canon": {
                    "overall_std_medians": {"DARP": {"dependency_bytes_std_median": 100.0, "index_build_ms_std_median": 1.0, "update_handling_ms_std_median": 0.1}},
                    "subsets": {k: {"event_ids": [f"E{i:02d}" for i in range(1, 19)], "calls_total": {a: 18 for a in ("Full-Reexec", "DepGraph-Base", "DARP")}} for k in ("all_18", "common_pass_base_darp", "common_pass_all3")},
                },
                "live_summary_csv": [{"event_id": f"E{i:02d}", "full_pass_cnt": "3", "base_pass_cnt": "3", "darp_pass_cnt": "3", "full_med_calls": "1", "base_med_calls": "1", "darp_med_calls": "1", "paired_med_diff_ms": "0.00"} for i in range(1, 19)],
                "live_proj_csv": [{} for _ in range(18)],
                "ev_p3_exact": {f"E{i:02d}": {"f_p50": Decimal(100), "b_p50": Decimal(100), "d_p50": Decimal(100), "df_p50_pct_exact": Decimal(0), "db_p50_pct_exact": Decimal(0)} for i in range(1, 19)},
                "subset_p3_exact": {k: {"f_p50": Decimal(100), "b_p50": Decimal(100), "d_p50": Decimal(100), "pct_full": Decimal(0), "pct_base": Decimal(0)} for k in ("all_18", "common_pass_base_darp", "common_pass_all3")},
                "short_summary_csv": [{"stream_id": f"SS0{i}", "budget_bytes": "1000", "ind_total_med_calls": "1", "ind_target_med_calls": "1", "ind_comp_med_calls": "0", "path_total_med_calls": "1", "path_target_med_calls": "1", "path_comp_med_calls": "0", "ind_pass_cnt": "3", "path_pass_cnt": "3", "ind_med_wall_ms": "100.00", "path_med_wall_ms": "100.00"} for i in range(1, 5)],
                "short_proj_csv": [{} for _ in range(4)],
                "short_p3_exact": {f"SS0{i}": {"ind_p50": Decimal(100), "pat_p50": Decimal(100), "pct_p50": Decimal(0)} for i in range(1, 5)},
            }
            aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)

            # Mut L5-A: bad README budget
            (td5_p / "README.md").write_text("去重工作集 25%（`1,119,944 B`）", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_rdm:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("README.md", str(ctx_rdm.exception))
            (td5_p / "README.md").write_text("去重工作集 25%（`1,000 B`）", encoding="utf-8")

            # Mut L5-B: corrupted thesis management overhead
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis.replace("1,504.0", "9,999.0"), encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_mgm:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=None)
            self.assertIn("mgmt_overhead", str(ctx_mgm.exception))

            # Mut L5-C: corrupted Table 1-2 aggregate call total
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis.replace("| 全部 18 事件汇总 | s | — | 54 / 54 / 54 | 18 / 18 / 18 |", "| 全部 18 事件汇总 | s | — | 54 / 54 / 54 | 99 / 18 / 18 |"), encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_agg:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("calls mismatch", str(ctx_agg.exception))

            # Mut L5-D: corrupted Table 1-3 local wall time
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis.replace("| ss1 | 1000 | x | 1 (1+0) vs 1 (1+0) | 3 / 3 | 100.00 vs 100.00 |", "| ss1 | 1000 | x | 1 (1+0) vs 1 (1+0) | 3 / 3 | 999.00 vs 100.00 |"), encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_t13w:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("local wall mismatch", str(ctx_t13w.exception))
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis, encoding="utf-8")

            # Mut L5-E: Exp 3 README reverted to 4/4 & handoff missing S-26
            (td5_p / "dataset" / "darp_eval" / "exp3_multiscene" / "README.md").write_text("4 项引擎单测 | 4/4 单测通过", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_er:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("exp3_multiscene/README.md", str(ctx_er.exception))
            (td5_p / "dataset" / "darp_eval" / "exp3_multiscene" / "README.md").write_text("5 项引擎单测 | 5/5 单测通过", encoding="utf-8")

            (td5_p / "SESSION_HANDOFF.md").write_text(clean_handoff.rsplit("\n", 2)[0] + "\n", encoding="utf-8")
            with self.assertRaises(aud.AuditError) as ctx_s26:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("S-01..S-26", str(ctx_s26.exception))
            (td5_p / "SESSION_HANDOFF.md").write_text(clean_handoff, encoding="utf-8")

            # Mut L5-F/G/H/I: obsolete short-stream claims in thesis AND design doc (pct + contradictory 18/24 alongside 15/24)
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(
                clean_thesis.replace("33.55%–41.06%", "36.58%–43.54%"), encoding="utf-8"
            )
            with self.assertRaises(aud.AuditError) as ctx_obs_tp:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("Obsolete short-stream token", str(ctx_obs_tp.exception))

            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(
                clean_thesis.replace("15/24", "18/24"), encoding="utf-8"
            )
            with self.assertRaises(aud.AuditError) as ctx_obs_tj:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("18/24", str(ctx_obs_tj.exception))
            (td5_p / "thesis" / "ch1" / "第一章_改后初稿_第五版.md").write_text(clean_thesis, encoding="utf-8")

            clean_design = "1,000 B\n目标任务 18/24，双方全通 15/24\n"
            (td5_p / "design" / "research" / "第五版第一章_实验设计_2026-12-11.md").write_text(
                clean_design + "补充：36.58%–43.54%\n", encoding="utf-8"
            )
            with self.assertRaises(aud.AuditError) as ctx_obs_dp:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("Obsolete short-stream token", str(ctx_obs_dp.exception))

            (td5_p / "design" / "research" / "第五版第一章_实验设计_2026-12-11.md").write_text(
                clean_design + "短流双任务全通 18/24\n", encoding="utf-8"
            )
            with self.assertRaises(aud.AuditError) as ctx_obs_dj:
                aud.audit_layer5_docs(td5_p, e1=None, e2=e2_syn, e3=e3_syn)
            self.assertIn("contradictory joint-pass 18/24", str(ctx_obs_dj.exception))


if __name__ == "__main__":
    unittest.main()
