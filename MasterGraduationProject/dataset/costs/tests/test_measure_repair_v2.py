"""Unit tests for Stage 1B SQL-injected repair_v2 benchmark."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

COSTS_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(COSTS_DIR))

import measure_repair_v2_sql_injected as rv2  # noqa: E402


class TestMeasureRepairV2(unittest.TestCase):
    def test_target_snapshot_mapping(self) -> None:
        self.assertEqual(rv2.target_snapshot_for_new_ver(1), "v0")
        self.assertEqual(rv2.target_snapshot_for_new_ver(2), "v1")
        self.assertEqual(rv2.target_snapshot_for_new_ver(3), "v2")

    def test_gold_numeric_evaluator_scalar_and_table(self) -> None:
        # Scalar exact + comma formatting
        res = rv2.evaluate_gold_numeric(
            "2024年2月成本税额合计为 1,848,417.35 元。",
            ["cost_amount_total"],
            [[1848417.35]],
        )
        self.assertTrue(res["gold_num_pass"])
        self.assertAlmostEqual(res["gold_num_recall"], 1.0)

        # Scalar percentage equivalence (0.2602 vs 26.02%)
        res_pct = rv2.evaluate_gold_numeric(
            "占比为 26.02%。",
            ["ratio"],
            [[0.2602]],
        )
        self.assertTrue(res_pct["gold_num_pass"])

        # Wrong number must fail
        res_bad = rv2.evaluate_gold_numeric(
            "成本税额合计为 999,999.00 元。",
            ["cost_amount_total"],
            [[1848417.35]],
        )
        self.assertFalse(res_bad["gold_num_pass"])

        # Table with skip_col_hints (rank_no & month skipped)
        ans_tbl = "| 2024-02 | RG07 | 85,627.33 | 1 |\n| 2024-03 | RG07 | 127,737.45 | 1 |\n| 2024-04 | RG01 | 112,427.29 | 1 |"
        res_tbl = rv2.evaluate_gold_numeric(
            ans_tbl,
            ["month", "region_code", "amount_total", "rank_no"],
            [["2024-02", "RG07", 85627.33, 1], ["2024-03", "RG07", 127737.45, 1], ["2024-04", "RG01", 112427.29, 1]],
        )
        self.assertTrue(res_tbl["gold_num_pass"])
        self.assertEqual(res_tbl["gold_num_total"], 3)

    def test_verify_json_parser_and_clustered_bootstrap(self) -> None:
        f, c, p, r = rv2.parse_verify_json('```json\n{"faithful": true, "complete": true, "reason": "一致"}\n```')
        self.assertTrue(f and c and p)
        self.assertEqual(r, "一致")

        recs = [
            {"event_id": "e1", "ok": 1},
            {"event_id": "e1", "ok": 1},
            {"event_id": "e2", "ok": 0},
            {"event_id": "e3", "ok": 1},
        ]
        ci = rv2.event_clustered_bootstrap_ci(
            recs, lambda rs: 100.0 * sum(x["ok"] for x in rs) / len(rs), n_boot=500, seed=42
        )
        self.assertEqual(ci["n_events"], 3)
        self.assertEqual(ci["n_pairs"], 4)
        self.assertAlmostEqual(ci["point"], 75.0)
        self.assertLessEqual(ci["ci95_lo"], ci["point"])
        self.assertGreaterEqual(ci["ci95_hi"], ci["point"])

    def test_numeric_parser_regressions_2026_12_10(self) -> None:
        """回归：修复千分位拆分 bug，并改为按候选显示精度容忍四舍五入。"""
        # 1) 不带千分位逗号的 4 位以上数字不得被拆开（5844.23 -> 584 + 4.23）
        toks = rv2.extract_numbers_from_text("平均耗时 5844.23 毫秒；合计 14321.39 元；环比 +704686.30")
        for expected in (5844.23, 14321.39, 704686.30):
            self.assertTrue(any(abs(t - expected) < 1e-9 for t in toks), f"missing {expected}")
        self.assertFalse(any(abs(t - 584.0) < 1e-9 for t in toks))

        # 2) 无逗号输出也必须能通过金标数值校验（标量与表格）
        self.assertTrue(rv2.evaluate_gold_numeric("合计 14321.39 元", ["amount"], [[14321.39]])["gold_num_pass"])
        table = "| RG05 | 14321.39 |\n| RG03 | 13208.11 |\n| RG01 | 14131.79 |"
        res_tbl = rv2.evaluate_gold_numeric(
            table, ["region", "amount"],
            [["RG05", 14321.39], ["RG03", 13208.11], ["RG01", 14131.79]],
        )
        self.assertTrue(res_tbl["gold_num_pass"])

        # 3) 允许候选按自己显示的精度四舍五入
        self.assertTrue(rv2.evaluate_gold_numeric("合计 5,556,902 元", ["amount"], [[5556902.19]])["gold_num_pass"])
        self.assertTrue(rv2.evaluate_gold_numeric("合计 5556902.2 元", ["amount"], [[5556902.19]])["gold_num_pass"])

        # 4) 相近但错误的大数不得因相对误差放行（旧 rel_tol=1e-3 会误判通过）
        self.assertFalse(rv2.evaluate_gold_numeric("合计 1,884,900 元", ["amount"], [[1883904.42]])["gold_num_pass"])

    def test_real_sql_injection_on_all_40_pairs(self) -> None:
        ctx = rv2.RepairV2Context("gemma-4-26b-a4b")
        self.assertEqual(len(ctx.repair_40), 40)
        for s in ctx.repair_40:
            snap = rv2.target_snapshot_for_new_ver(int(s["new_ver"]))
            out = ctx.exec_sql(snap, s["task_id"])
            self.assertIsNone(out.get("error"), f"{s['pair_id']} SQL failed on {snap}: {out.get('error')}")
            pv = ctx.sql_preview_str(snap, s["task_id"])
            self.assertIn(snap, pv)
            loc_m, full_m = rv2.build_repair_v2_messages(
                s, s["old_resp_text"], "doc", "rag", pv, snap
            )
            self.assertIn(pv[:40], loc_m[1]["content"])
            self.assertIn(pv[:40], full_m[1]["content"])
            vf_m = rv2.build_verify_v2_messages(s, "doc", pv, snap, "ans")
            self.assertIn(pv[:40], vf_m[1]["content"])


if __name__ == "__main__":
    unittest.main()
