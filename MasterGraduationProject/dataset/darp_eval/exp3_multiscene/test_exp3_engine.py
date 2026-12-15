"""Unit tests for Exp 3 execution engine (4 arms, 3-layer version catalog, fail-closed fallbacks)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

EXP_DIR = Path(__file__).resolve().parent
if str(EXP_DIR) not in sys.path:
    sys.path.insert(0, str(EXP_DIR))

import exp3_engine as eng  # noqa: E402


class TestExp3Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.contract = json.loads((EXP_DIR / "SCHEMA_CONTRACT.json").read_text(encoding="utf-8"))
        cls.docs_v0 = [
            json.loads(line)
            for line in (EXP_DIR / "docs" / "docs_v0.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        cls.docs_by_eid: dict[str, list[dict]] = {}
        for line in (EXP_DIR / "docs" / "docs_events.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cls.docs_by_eid.setdefault(row["event_id"], []).append(row)
        # Use fast BM25 retriever in unit tests (real ONNX tested in controlled/live runner)
        cls.retriever = eng.MetadataFilteredRetriever(use_onnx=False)
        cls.exec = eng.Exp3Executor(
            contract=cls.contract,
            docs_v0=cls.docs_v0,
            docs_by_eid=cls.docs_by_eid,
            retriever=cls.retriever,
        )

    def _load_ov(self, eid: str) -> dict:
        return json.loads((EXP_DIR / "events" / f"{eid}.json").read_text(encoding="utf-8"))["online_visible"]

    def test_online_isolation_rejects_eval_only_leak(self) -> None:
        ev = json.loads((EXP_DIR / "events" / "E01.json").read_text(encoding="utf-8"))
        bad = dict(ev["online_visible"])
        bad["expected_branches_target"] = ["fixed"]
        with self.assertRaises(eng.OnlineIsolationError):
            eng.assert_online_clean(bad, set(self.contract["forbidden_online_keys"]))

    def test_partition_prover_fail_closed_cases(self) -> None:
        e10 = self._load_ov("E10")
        ok, info = eng.statically_provable_partition(
            "SELECT COUNT(*) FROM fact_inventory_snapshot f JOIN dim_store ds ON f.store_key=ds.store_id WHERE ds.region_code='RG02' AND f.is_deleted=0",
            {"table": "fact_inventory_snapshot", "partition_col": "region_code", "partition_val": "RG02"},
            self.contract,
            e10["base_version_catalog"],
            e10["target_version_catalog"],
            e10["notification"],
        )
        self.assertTrue(ok)
        self.assertEqual(info, ("fact_inventory_snapshot", "region_code", "RG02"))

        # OR predicate -> fail closed
        ok_or, _ = eng.statically_provable_partition(
            "SELECT COUNT(*) FROM fact_invoices WHERE (date_key BETWEEN 20240101 AND 20240131 OR date_key BETWEEN 20240401 AND 20240430)",
            {"table": "fact_invoices", "partition_col": "date_month", "partition_val": "2024-04"},
            self.contract,
            e10["base_version_catalog"],
            e10["target_version_catalog"],
            e10["notification"],
        )
        self.assertFalse(ok_or)

        # Joined dim_store bumped -> fail closed
        cat_dim_bumped = json.loads(json.dumps(e10["target_version_catalog"]))
        cat_dim_bumped["tables"]["dim_store"] = 2
        ok_dim, _ = eng.statically_provable_partition(
            "SELECT COUNT(*) FROM fact_inventory_snapshot f JOIN dim_store ds ON f.store_key=ds.store_id WHERE ds.region_code='RG02'",
            {"table": "fact_inventory_snapshot", "partition_col": "region_code", "partition_val": "RG02"},
            self.contract,
            e10["base_version_catalog"],
            cat_dim_bumped,
            e10["notification"],
        )
        self.assertFalse(ok_dim)

    def test_mechanism_separation_across_key_events(self) -> None:
        # E01: scope index avoids conservative domain widen (DARP=1 call vs DepGraph-Base/Strong=2 calls)
        e01 = self._load_ov("E01")
        r_base = self.exec.run_event(online_visible=e01, arm="DepGraph-Base", mode="controlled")
        r_str = self.exec.run_event(online_visible=e01, arm="DepGraph-Strong", mode="controlled")
        r_darp = self.exec.run_event(online_visible=e01, arm="DARP", mode="controlled")
        c_base = len(r_base["log"]["rag_executed"]) + len(r_base["log"]["sql_executed"])
        c_str = len(r_str["log"]["rag_executed"]) + len(r_str["log"]["sql_executed"])
        c_darp = len(r_darp["log"]["rag_executed"]) + len(r_darp["log"]["sql_executed"])
        self.assertEqual((c_base, c_str, c_darp), (2, 2, 1))

        # E15: branch revocation skips rag_t5_wh_rule, keeps it pending, STILL verifies shared rag_t5_ops_overview
        e15 = self._load_ov("E15")
        e15_base = self.exec.run_event(online_visible=e15, arm="DepGraph-Base", mode="controlled")
        e15_darp = self.exec.run_event(online_visible=e15, arm="DARP", mode="controlled")
        self.assertIn("rag_t5_wh_rule", [x["step_id"] for x in e15_base["log"]["rag_executed"]])
        self.assertNotIn("rag_t5_wh_rule", [x["step_id"] for x in e15_darp["log"]["rag_executed"]])
        self.assertIn("rag_t5_ops_overview", [x["step_id"] for x in e15_darp["log"]["rag_executed"]])
        self.assertIn("rag_t5_wh_rule", e15_darp["remaining_pending_rag"])

        # E03: global snapshot bump -> all 3 SQL calls recomputed across all arms (0 local advantage over DepGraph-Base)
        e03 = self._load_ov("E03")
        for arm in ("DepGraph-Base", "DepGraph-Strong", "DARP"):
            res = self.exec.run_event(online_visible=e03, arm=arm, mode="controlled")
            self.assertEqual(len(res["log"]["sql_executed"]), 3)

    def test_public_metadata_isolation_and_short_streams_controlled(self) -> None:
        e15_full = json.loads((EXP_DIR / "events" / "E15.json").read_text(encoding="utf-8"))
        schema = self.exec._build_public_table_schema(e15_full["online_visible"]["target_version_catalog"])
        tax = self.exec._build_public_rag_taxonomy()
        eng.assert_online_clean(schema, set(self.contract["forbidden_online_keys"]))
        eng.assert_online_clean(tax, set(self.contract["forbidden_online_keys"]))
        self.assertIn("fact_shipments", schema["key_table_columns"])
        self.assertGreater(len(tax["available_domain_subtopics"]), 0)

        specs = json.loads((EXP_DIR / "short_streams.json").read_text(encoding="utf-8"))["streams"]
        comp_map = {"T1": "E01", "T2": "E04", "T5": "E13", "T6": "E16"}
        for sp in specs:
            t_ev = json.loads((EXP_DIR / "events" / f"{sp['source_event']}.json").read_text(encoding="utf-8"))
            c_ev = json.loads((EXP_DIR / "events" / f"{comp_map[sp['competing_task']]}.json").read_text(encoding="utf-8"))
            for strat in sp["strategies"]:
                out = self.exec.run_short_stream(
                    stream_spec=sp,
                    target_ev=t_ev,
                    competing_ev=c_ev,
                    retention_strategy=strat,
                    mode="controlled",
                )
                self.assertLessEqual(out["used_bytes"], out["budget_bytes"])
                self.assertGreater(len(out["retained_before_update"]), 0)

    def test_score_run_strict_one_to_one_and_short_stream_symmetry(self) -> None:
        import run_exp3_multiscene as rx

        # E07 has 2 expected SQL steps with identical rows [[6, 12.0]]; dropping 1 MUST fail 1-to-1 scoring!
        e07 = json.loads((EXP_DIR / "events" / "E07.json").read_text(encoding="utf-8"))
        ctrl = self.exec.run_event(online_visible=e07["online_visible"], arm="Full-Reexec", mode="controlled")
        sc_full = rx._score_run(ctrl, e07["eval_only"])
        self.assertTrue(sc_full["quality_pass"])

        fake_missing = {
            "log": ctrl["log"],
            "rag_results": ctrl["rag_results"],
            "sql_results": {k: v for k, v in ctrl["sql_results"].items() if k != "sql_shipments_103"},
        }
        sc_drop = rx._score_run(fake_missing, e07["eval_only"])
        self.assertFalse(sc_drop["quality_pass"])
        self.assertEqual(sc_drop["sql_matched"], sc_full["sql_total"] - 1)

        # Short-stream path valuation MUST be permutation-invariant under swapping tasks and keep budget deterministic
        specs = json.loads((EXP_DIR / "short_streams.json").read_text(encoding="utf-8"))["streams"]
        e08 = json.loads((EXP_DIR / "events" / "E08.json").read_text(encoding="utf-8"))
        e13 = json.loads((EXP_DIR / "events" / "E13.json").read_text(encoding="utf-8"))
        e08_clean = {"online_visible": e08["online_visible"]}
        e13_clean = {"online_visible": e13["online_visible"]}
        out_ab = self.exec.run_short_stream(
            stream_spec=specs[1], target_ev=e08_clean, competing_ev=e13_clean,
            retention_strategy="unified_path_value", mode="controlled",
        )
        out_ba = self.exec.run_short_stream(
            stream_spec=specs[1], target_ev=e13_clean, competing_ev=e08_clean,
            retention_strategy="unified_path_value", mode="controlled",
        )
        def _swap(role_id: str) -> str:
            if role_id.startswith("target::"):
                return "competing::" + role_id.split("::", 1)[1]
            return "target::" + role_id.split("::", 1)[1]
        self.assertEqual(out_ab["budget_bytes"], out_ba["budget_bytes"])
        self.assertEqual({_swap(x) for x in out_ab["retained_before_update"]}, set(out_ba["retained_before_update"]))

        # Short-stream independent valuation must use identical p_clean & greedy eviction + include build/retention timing
        out_ind = self.exec.run_short_stream(
            stream_spec=specs[3],
            target_ev=json.loads((EXP_DIR / "events" / "E15.json").read_text(encoding="utf-8")),
            competing_ev=json.loads((EXP_DIR / "events" / "E16.json").read_text(encoding="utf-8")),
            retention_strategy="unified_independent_value",
            mode="controlled",
        )
        out_path = self.exec.run_short_stream(
            stream_spec=specs[3],
            target_ev=json.loads((EXP_DIR / "events" / "E15.json").read_text(encoding="utf-8")),
            competing_ev=json.loads((EXP_DIR / "events" / "E16.json").read_text(encoding="utf-8")),
            retention_strategy="unified_path_value",
            mode="controlled",
        )
        self.assertIn("cache_build_ms", out_path)
        self.assertIn("retention_select_ms", out_path)
        expected_wall = round(
            out_path["cache_build_ms"]
            + out_path["retention_select_ms"]
            + out_path["update_handling_ms"]
            + out_path["target_wall_ms"]
            + out_path["competing_wall_ms"],
            2,
        )
        self.assertEqual(out_path["stream_total_wall_ms"], expected_wall)

        # SS04 competing task T6 replays base_db -> MUST score 7/7 PASS against truth_v0 (and fail truth_target!)
        e16_full = json.loads((EXP_DIR / "events" / "E16.json").read_text(encoding="utf-8"))
        v0_doc_ids = {str(d["doc_id"]) for d in self.docs_v0}
        sc_v0 = rx._score_run(
            out_path["comp_res"],
            e16_full["eval_only"],
            use_base_truth=True,
            base_rag_expected=out_path["comp_base_rag_expected"],
            v0_doc_ids=v0_doc_ids,
        )
        sc_tgt = rx._score_run(out_path["comp_res"], e16_full["eval_only"])
        self.assertTrue(sc_v0["quality_pass"])
        self.assertEqual((sc_v0["sql_matched"], sc_v0["sql_total"]), (7, 7))
        self.assertFalse(sc_tgt["quality_pass"])

        # SS01 competing task E01 MUST stay strictly isolated to docs_v0 (no doc_refund_supp_e01) even on replay,
        # and cached competing answer hits (e.g. SS01 path) MUST retain verifiable pre-cache v0 step results
        e01_full = json.loads((EXP_DIR / "events" / "E01.json").read_text(encoding="utf-8"))
        out_ss01_ind = self.exec.run_short_stream(
            stream_spec=specs[0],
            target_ev=json.loads((EXP_DIR / "events" / "E05.json").read_text(encoding="utf-8")),
            competing_ev=e01_full,
            retention_strategy="unified_independent_value",
            mode="controlled",
        )
        out_ss01_path = self.exec.run_short_stream(
            stream_spec=specs[0],
            target_ev=json.loads((EXP_DIR / "events" / "E05.json").read_text(encoding="utf-8")),
            competing_ev=e01_full,
            retention_strategy="unified_path_value",
            mode="controlled",
        )
        self.assertFalse(out_ss01_ind["competing_resp_hit"])
        sc_ss01_ind = rx._score_run(
            out_ss01_ind["comp_res"], e01_full["eval_only"],
            use_base_truth=True, base_rag_expected=out_ss01_ind["comp_base_rag_expected"], v0_doc_ids=v0_doc_ids,
        )
        self.assertTrue(sc_ss01_ind["quality_pass"])
        self.assertEqual(sc_ss01_ind["non_base_docs"], [])
        self.assertNotIn("doc_refund_supp_e01", {d for docs in sc_ss01_ind["rag_step_doc_ids"].values() for d in docs})

        self.assertTrue(out_ss01_path["competing_resp_hit"])
        sc_ss01_path = rx._score_run(
            out_ss01_path["comp_res"], e01_full["eval_only"],
            use_base_truth=True, base_rag_expected=out_ss01_path["comp_base_rag_expected"], v0_doc_ids=v0_doc_ids,
        )
        self.assertTrue(sc_ss01_path["quality_pass"])
        self.assertGreater(len(sc_ss01_path["sql_step_summaries"]), 0)
        self.assertGreater(len(sc_ss01_path["rag_step_doc_ids"]), 0)

        # Strict 1-to-1 RAG matching: one RAG result containing two docs MUST NOT satisfy two expected RAG steps
        fake_single_rag = {
            "log": {"rag_executed": [], "sql_executed": [], "rag_reused": [], "sql_reused": [], "fallbacks": 0},
            "rag_results": {"only_step": {"doc_ids": ["doc_a", "doc_b"]}},
            "sql_results": out_ss01_ind["comp_res"]["sql_results"],
        }
        sc_one_rag_two_steps = rx._score_run(
            fake_single_rag, e01_full["eval_only"],
            use_base_truth=True, base_rag_expected={"s1": ["doc_a"], "s2": ["doc_b"]}, v0_doc_ids={"doc_a", "doc_b"},
        )
        self.assertFalse(sc_one_rag_two_steps["quality_pass"])
        self.assertEqual(sc_one_rag_two_steps["rag_covered"], 1)

        # Non-base document in base_v0 replay MUST fail even if expected subset is satisfied
        fake_nonbase_rag = {
            "log": {"rag_executed": [], "sql_executed": [], "rag_reused": [], "sql_reused": [], "fallbacks": 0},
            "rag_results": {"s1": {"doc_ids": ["doc_a", "doc_future_illegal"]}},
            "sql_results": out_ss01_ind["comp_res"]["sql_results"],
        }
        sc_nonbase = rx._score_run(
            fake_nonbase_rag, e01_full["eval_only"],
            use_base_truth=True, base_rag_expected={"s1": ["doc_a"]}, v0_doc_ids={"doc_a"},
        )
        self.assertFalse(sc_nonbase["quality_pass"])
        self.assertEqual(sc_nonbase["non_base_docs"], ["doc_future_illegal"])

        # Independent permutation check too
        out_ind_ba = self.exec.run_short_stream(
            stream_spec=specs[1], target_ev=e13_clean, competing_ev=e08_clean,
            retention_strategy="unified_independent_value", mode="controlled",
        )
        out_ind_ab = self.exec.run_short_stream(
            stream_spec=specs[1], target_ev=e08_clean, competing_ev=e13_clean,
            retention_strategy="unified_independent_value", mode="controlled",
        )
        self.assertEqual({_swap(x) for x in out_ind_ab["retained_before_update"]}, set(out_ind_ba["retained_before_update"]))


if __name__ == "__main__":
    unittest.main()
