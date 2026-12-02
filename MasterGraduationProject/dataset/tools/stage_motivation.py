"""把数据集投影到动机实验的目录约定（exp_motivation/data/）。

动机实验文档要求 5 个固定文件名。本脚本只做复制与校验，不修改内容；
模型相关列为空时给出显式警告，避免把模板误当实测数据使用。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import io  # noqa: E402

DST = ROOT.parent / "exp_motivation" / "data"

MAP = {
    "docs_versioned.jsonl": "events/docs_versioned.jsonl",
    "request_stream.jsonl": "events/request_stream.jsonl",
    "update_events.jsonl": "events/update_events.jsonl",
    "act_plan_pool.json": "events/act_plan_pool.json",
    "real_calibration_300.csv": "events/real_calibration_300.csv",
    "update_impact_summary.jsonl": "events/update_impact_summary.jsonl",
    "fallback_costs.csv": "costs/fallback_costs.csv",
    "tool_cost_model.json": "costs/tool_cost_model.json",
    "rag_rerank_costs.csv": "costs/rag_rerank_costs.csv",
    "rag_ir_eval.csv": "costs/rag_ir_eval.csv",
    "act_toolchain_costs.csv": "costs/act_toolchain_costs.csv",
    "act_prod_costs.csv": "costs/act_prod_costs.csv",
    "act_prod_linux_costs.csv": "costs/act_prod_linux_costs.csv",
    "act_value_diagnostics.json": "costs/act_value_diagnostics.json",
    "deployment_profiles.json": "costs/deployment_profiles.json",
    "fast_calibration_50.csv": "events/fast_calibration_50.csv",
    "real_calibration_300_gemma-4-26b-a4b.csv": "embeddings/calibration/models/gemma-4-26b-a4b/main_300.csv",
    "gemma4_suite_summary.json": "embeddings/calibration/models/gemma-4-26b-a4b/suite_summary.json",
    "gpt_oss_20b_suite_summary.json": "embeddings/calibration/models/gpt-oss-20b/suite_summary.json",
    "qwen3_gpu02_suite_summary.json": "embeddings/calibration/models/qwen3.8-27b-gpu02/suite_summary.json",
    "model_concurrency_costs.csv": "costs/model_concurrency_costs.csv",
    "model_comparison.json": "costs/model_comparison.json",
    "rag_rerank_scale_costs.csv": "costs/rag_rerank_scale_costs.csv",
    "rag_ir_scale_eval.csv": "costs/rag_ir_scale_eval.csv",
    "rag_rerank_gpu_costs.csv": "costs/rag_rerank_gpu_costs.csv",
    "rag_ir_gpu_eval.csv": "costs/rag_ir_gpu_eval.csv",
    "rag_rerank_scale_gpu_costs.csv": "costs/rag_rerank_scale_gpu_costs.csv",
    "rag_ir_scale_gpu_eval.csv": "costs/rag_ir_scale_gpu_eval.csv",
    "trace_grafting_diagnostics.json": "events/trace_grafting_diagnostics.json",
}


def main() -> int:
    DST.mkdir(parents=True, exist_ok=True)
    for dst_name, src_rel in MAP.items():
        src = ROOT / src_rel
        assert src.is_file(), f"缺源文件 {src_rel}"
        shutil.copy2(src, DST / dst_name)
        print(f"copied {src_rel} -> {DST / dst_name}")

    cal = DST / "real_calibration_300.csv"
    lines = cal.read_text(encoding="utf-8").splitlines()
    head = lines[0].split(",")
    empty_cols = []
    for i, col in enumerate(head):
        if col == "req_id":
            continue
        vals = [ln.split(",")[i].strip() for ln in lines[1:] if ln.count(",") >= len(head) - 1]
        if not any(v not in ("", "NA") for v in vals):
            empty_cols.append(col)
    if empty_cols:
        print("\n[警告] 以下列全为空，必须先回填再跑动机实验：", empty_cols)
        print("      这些是模型相关耗时/费用，本系统不代造；回填方式见 events/CALIBRATION.md")

    note = DST / "README_GENERATED.md"
    note.write_text(
        "# 由 dataset/tools/stage_motivation.py 生成\n\n"
        f"本目录的 {len(MAP)} 个文件来自 `dataset/`（`dataset-v0.9.0` 全实测同源投影）。\n"
        "包含慢模型 (`real_calibration_300.csv`)、四部署三家族对比 (`qwen3_gpu02_suite_summary.json`、"
        "`gpt_oss_20b_suite_summary.json`、`real_calibration_300_gemma-4-26b-a4b.csv`、`gemma4_suite_summary.json`)、现代六阶段重排 RAG "
        "(`rag_rerank_costs.csv` / `rag_rerank_scale_costs.csv` 及 RTX 3090 GPU 对照 `rag_rerank_gpu_costs.csv` / `rag_rerank_scale_gpu_costs.csv`)、"
        "生产级 444.5 万行 ACT 网关 (`act_prod_costs.csv` 及 64 核 Linux 服务器对照 `act_prod_linux_costs.csv`)、真实生产追踪嫁接诊断 "
        "(`trace_grafting_diagnostics.json`)、多部署画像 (`deployment_profiles.json`) 与更新影响面 "
        "(`update_impact_summary.jsonl`)。\n"
        "重新生成：`python dataset/tools/stage_motivation.py`。\n",
        encoding="utf-8", newline="\n")
    print(f"\n完成：{DST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
