"""verify_plan_e2e_quality 纯本地单元测试（无 GPU 依赖）。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common import io  # noqa: E402
from costs.verify_plan_e2e_quality import (  # noqa: E402
    build_compact_schema_prompt,
    build_user_prompt,
    compare_values_only,
    exact_mcnemar_test,
    extract_sql_from_text,
)


class TestVerifyPlanE2EQuality(unittest.TestCase):
    def test_extract_sql_from_fenced_and_plain_text(self) -> None:
        raw1 = "思考完毕：\n```sql\nWITH t AS (SELECT 1 AS x)\nSELECT x FROM t;\n```\n解释说明。"
        self.assertEqual(extract_sql_from_text(raw1), "WITH t AS (SELECT 1 AS x)\nSELECT x FROM t")

        raw2 = "好的，SQL 如下：SELECT a, b FROM fact_orders WHERE is_deleted = 0; 以上为查询。"
        self.assertEqual(extract_sql_from_text(raw2), "SELECT a, b FROM fact_orders WHERE is_deleted = 0")

        self.assertEqual(extract_sql_from_text(""), "")

    def test_compare_values_only_alias_and_col_order_invariant(self) -> None:
        gold = {"columns": ["region_code", "amount_total"], "rows": [["RG01", 100.1234567], ["RG02", 50.0]], "error": None}
        # 列别名不同且列序/行序调换，但值在 6 位小数内完全一致
        pred_ok = {"columns": ["total_amt", "region"], "rows": [[50, "RG02"], [100.1234571, "RG01"]], "error": None}
        self.assertTrue(compare_values_only(gold, pred_ok, ordered=False)["equal"])

        # 数值偏差应判 False
        pred_bad_val = {"columns": ["region_code", "amount_total"], "rows": [["RG01", 99.0], ["RG02", 50.0]], "error": None}
        self.assertFalse(compare_values_only(gold, pred_bad_val, ordered=False)["equal"])

        # 行数不同应判 False
        pred_bad_cnt = {"columns": ["region_code", "amount_total"], "rows": [["RG01", 100.123457]], "error": None}
        self.assertFalse(compare_values_only(gold, pred_bad_cnt, ordered=False)["equal"])

        # 执行出错应判 False
        pred_err = {"columns": [], "rows": [], "error": "SQL 执行失败：no such column"}
        self.assertFalse(compare_values_only(gold, pred_err, ordered=False)["equal"])

    def test_exact_mcnemar_test(self) -> None:
        # 零分歧 -> p = 1.0
        r0 = exact_mcnemar_test([True, True, False], [True, True, False])
        self.assertEqual(r0["discordant_pairs"], 0)
        self.assertEqual(r0["mcnemar_exact_p"], 1.0)

        # 6 vs 0 单边分歧 -> 2 * (1/64) = 0.03125
        r1 = exact_mcnemar_test([True] * 6 + [False] * 4, [False] * 10)
        self.assertEqual(r1["left_only_pass"], 6)
        self.assertEqual(r1["right_only_pass"], 0)
        self.assertAlmostEqual(r1["mcnemar_exact_p"], 0.03125, places=6)

    def test_prompt_contains_no_gold_sql_leak(self) -> None:
        tables = io.read_json(ROOT / "contracts" / "tables.json")
        pool = io.read_json(ROOT / "events" / "act_plan_pool.json")
        sys_p = build_compact_schema_prompt(tables, pool)
        self.assertIn("fact_invoices", sys_p)
        self.assertIn("plan_15=fact_invoices", sys_p)

        reqs = {r["req_id"]: r for r in io.read_jsonl(ROOT / "events" / "request_stream.jsonl")}
        tasks = {t["task_id"]: t for t in io.read_jsonl(ROOT / "tasks" / "tasks.jsonl")}
        pa30 = next(io.read_jsonl(ROOT / "costs" / "plan_slot_binding_30.jsonl"))
        req = reqs[pa30["req_id"]]
        gold_sql = tasks[pa30["task_id"]]["gold_sql"]
        user_p = build_user_prompt(req, "[doc] 示例证据", "\n".join(pa30["bound_steps"]))
        self.assertNotIn(gold_sql.strip(), user_p)
        self.assertNotIn("gold_sql", user_p)
        self.assertNotIn("cluster_id", user_p)


if __name__ == "__main__":
    unittest.main()
