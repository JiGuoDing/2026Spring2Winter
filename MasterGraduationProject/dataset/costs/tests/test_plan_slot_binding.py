"""plan_slot_binding 模块单元测试。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common import io  # noqa: E402
from costs.plan_slot_binding import (  # noqa: E402
    ONLINE_VISIBLE_REQ_FIELDS,
    PlanTemplateCache,
    abstract_plan_template,
    bind_and_validate,
    extract_plan_slots,
    project_online_request,
)


def _load_acts_by_key() -> dict[str, dict]:
    pool = io.read_json(ROOT / "events" / "act_plan_pool.json")
    return {a["act_key"]: a for a in pool["acts"]}


def _load_plan_requests() -> list[dict]:
    return [r for r in io.read_jsonl(ROOT / "events" / "request_stream.jsonl") if "plan" in r["obj_types"]]


class TestPlanSlotBinding(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.acts_by_key = _load_acts_by_key()
        cls.plan_reqs = _load_plan_requests()
        cls.split = io.read_json(ROOT / "contracts" / "ONLINE_EVAL_SPLIT.json")

    def test_online_visible_whitelist_matches_contract(self) -> None:
        contract_online = set(self.split["tables"]["request_stream"]["online_visible"])
        contract_eval = set(self.split["tables"]["request_stream"]["eval_only"])
        self.assertEqual(set(ONLINE_VISIBLE_REQ_FIELDS), contract_online)
        self.assertFalse(set(ONLINE_VISIBLE_REQ_FIELDS) & contract_eval)

        sample = self.plan_reqs[0]
        projected = project_online_request(sample)
        for ev_key in contract_eval:
            self.assertNotIn(ev_key, projected)

    def test_all_954_plan_requests_extract_cleanly_without_eval_fields(self) -> None:
        patterns_seen: set[str] = set()
        for raw_req in self.plan_reqs:
            # 刻意删除全部 eval_only 字段后再传入在线模块
            online_only = project_online_request(raw_req)
            slots = extract_plan_slots(online_only)
            self.assertNotEqual(slots.query_pattern, "unknown", msg=raw_req["req_id"])
            self.assertTrue(slots.time_window, msg=raw_req["req_id"])
            self.assertTrue(slots.filters, msg=raw_req["req_id"])
            self.assertTrue(slots.metric_name, msg=raw_req["req_id"])
            self.assertGreater(slots.checks_traversed, 5)
            patterns_seen.add(slots.query_pattern)
        self.assertEqual(
            patterns_seen,
            {
                "window_topk",
                "window_monthly_top1",
                "window_monthly_mom",
                "above_entity_avg_rows",
                "above_group_avg",
                "exists_semijoin",
                "group_ratio",
                "two_stage_entity_agg",
            },
        )

    def test_cross_task_binding_replaces_source_values_without_leak(self) -> None:
        # 选取同一 domain 与同一 query_pattern 但不同时间窗/不同工具/不同 Top-K 的两条请求
        by_key: dict[tuple[str, str], list[dict]] = {}
        for r in self.plan_reqs:
            sl = extract_plan_slots(r)
            by_key.setdefault((sl.domain, sl.query_pattern), []).append(r)

        src_req = tgt_req = None
        for (_, pat), group in by_key.items():
            if pat != "window_topk":
                continue
            for i in range(len(group)):
                si = extract_plan_slots(group[i])
                for j in range(i + 1, len(group)):
                    sj = extract_plan_slots(group[j])
                    if si.act_key != sj.act_key and si.time_window != sj.time_window:
                        src_req, tgt_req = group[i], group[j]
                        break
                if src_req:
                    break
            if src_req:
                break

        self.assertIsNotNone(src_req)
        self.assertIsNotNone(tgt_req)
        src_sl = extract_plan_slots(src_req)
        tgt_sl = extract_plan_slots(tgt_req)

        fake_llm_plan = (
            f"1. 检索口径。\n2. 调用 {src_sl.act_key} 查询 {src_sl.time_window} 数据。\n"
            f"3. 用窗口函数取前 {src_sl.top_k} 个。\n4. 输出回答。"
        )
        tpl = abstract_plan_template(project_online_request(src_req), fake_llm_plan)
        self.assertIsNotNone(tpl)
        res = bind_and_validate(tpl, project_online_request(tgt_req), self.acts_by_key)
        self.assertTrue(res.ok, msg=res.reason)
        joined = "\n".join(res.bound_steps)
        self.assertIn(tgt_sl.time_window, joined)
        self.assertIn(tgt_sl.act_key, joined)
        self.assertNotIn(src_sl.time_window, joined)
        self.assertNotIn(src_sl.act_key, joined)
        self.assertIn(tgt_sl.time_window, res.bound_llm_text)
        self.assertNotIn(src_sl.act_key, res.bound_llm_text)

    def test_precondition_gates_intercept_all_invalid_cases(self) -> None:
        r0 = project_online_request(self.plan_reqs[0])
        sl0 = extract_plan_slots(r0)
        tpl = abstract_plan_template(r0, "1. 检索 2. 取数 3. 逻辑 4. 作答")
        self.assertIsNotNone(tpl)

        # 1) 查询模式不兼容
        other_pat_req = next(
            project_online_request(r)
            for r in self.plan_reqs
            if extract_plan_slots(r).query_pattern != sl0.query_pattern
        )
        res_pat = bind_and_validate(tpl, other_pat_req, self.acts_by_key, require_same_domain=False)
        self.assertFalse(res_pat.ok)
        self.assertTrue(res_pat.reason.startswith("pattern_mismatch"))

        # 2) 缺失时间窗（必填槽位缺失）
        no_date = dict(r0, query_text="帮我查一下大区税额排名，用窗口函数取前 3 个？口径按剔除作废行。")
        res_date = bind_and_validate(tpl, no_date, self.acts_by_key)
        self.assertFalse(res_date.ok)
        self.assertIn("missing_required_slot:time_window", res_date.reason)

        # 3) 不可用或非只读工具
        bad_act = dict(r0, act_key="act_nonexistent_write_op")
        res_act = bind_and_validate(tpl, bad_act, self.acts_by_key)
        self.assertFalse(res_act.ok)
        self.assertTrue(res_act.reason.startswith("act_unavailable_or_non_readonly"))

        non_ro_acts = {k: dict(v, readonly=False) for k, v in self.acts_by_key.items()}
        res_ro = bind_and_validate(tpl, r0, non_ro_acts)
        self.assertFalse(res_ro.ok)
        self.assertTrue(res_ro.reason.startswith("act_unavailable_or_non_readonly"))

        # 4) 非法权限
        bad_perm = dict(r0, permission="anonymous_guest")
        res_perm = bind_and_validate(tpl, bad_perm, self.acts_by_key)
        self.assertFalse(res_perm.ok)
        self.assertTrue(res_perm.reason.startswith("invalid_permission"))

    def test_chronological_cache_no_future_template_leak(self) -> None:
        cache = PlanTemplateCache(self.acts_by_key, key_mode="domain_pattern")
        hits = misses = 0
        for raw_req in self.plan_reqs:
            req = project_online_request(raw_req)
            res = cache.lookup_and_bind(req)
            if res is None:
                misses += 1
                tpl = cache.admit_from_llm_plan(req, "1. 检索 2. 取数 3. 计算 4. 作答")
                self.assertIsNotNone(tpl)
            else:
                self.assertTrue(res.ok, msg=res.reason)
                hits += 1
                # 验证命中模板必然创建于当前请求之前
                tpl = cache._store[cache._make_key(res.slots)]
                self.assertLessEqual(tpl.created_at, req["timestamp"])
        self.assertEqual(misses, len(cache))
        self.assertGreater(misses, 0)
        self.assertEqual(hits, len(self.plan_reqs) - misses)


if __name__ == "__main__":
    unittest.main()
