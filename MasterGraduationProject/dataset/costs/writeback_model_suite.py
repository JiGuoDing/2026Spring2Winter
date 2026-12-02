"""将指定模型槽位的全量标定结果规范写回数据集交付表（v0.7.0，永不破坏 v0.3.0 冻结主干）。

用法：
  python dataset/costs/writeback_model_suite.py --model-slot gemma-4-26b-a4b

写回范围：
  1. events/fast_calibration_50.csv      : 从 main_300.csv 精确投影 50 条快模型样本；
  2. costs/path_costs.csv                : 为该模型槽位写入真实 partial_repair/rewrite、dual_verify、
                                           full_regen/generate、plan/generate、plan/adapt 行（measured=backfill）；
  3. costs/fallback_costs.csv            : 用 plan_adapt_30 实测填满 plan_adapt_rework_fallback（消除最后 pending）；
  4. costs/model_concurrency_costs.csv   : 写入该模型 c=1/8/16 并发实测表（measured=1）；
  5. costs/model_comparison.json         : 自动汇总所有已测模型槽位 + v0.3.0 local-qwen3-8-27b 横向对比表；
  6. config/params.json                  : 更新 repair_calibration / fast_calibration 状态与 model_suites 登记。
"""
from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import io  # noqa: E402

MODELS_DIR = ROOT / "embeddings" / "calibration" / "models"
COSTS_CSV = ROOT / "costs" / "path_costs.csv"
FALLBACK_CSV = ROOT / "costs" / "fallback_costs.csv"
MODEL_CONC_CSV = ROOT / "costs" / "model_concurrency_costs.csv"
MODEL_COMP_JSON = ROOT / "costs" / "model_comparison.json"
FAST_50_CSV = ROOT / "events" / "fast_calibration_50.csv"
FAST_50_SAMPLE = ROOT / "events" / "fast_calibration_sample_50.jsonl"
PARAMS_PATH = ROOT / "config" / "params.json"


def _upsert_path_cost(rows: list[dict], new_row: dict) -> None:
    key = (new_row["path"], new_row["stage"], new_row["model"], str(new_row["concurrency"]))
    for i, r in enumerate(rows):
        if (r["path"], r["stage"], r["model"], str(r["concurrency"])) == key:
            rows[i] = new_row
            return
    rows.append(new_row)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-slot", required=True)
    ap.add_argument(
        "--keep-fast-slot",
        action="store_true",
        help="保留既有快模型槽位(fast_calibration_50.csv / fallback_costs.csv / P3)，仅追加多模型对比与 path/concurrency 表",
    )
    args = ap.parse_args()

    slot = args.model_slot
    mdir = MODELS_DIR / slot
    sum_path = mdir / "suite_summary.json"
    assert sum_path.is_file(), f"缺少汇总文件 {sum_path}"
    summ = io.read_json(sum_path)
    served = summ["served_model"]

    # 1) 投影 fast_calibration_50.csv（从 main_300.csv 精确提取 50 条）
    main_csv = mdir / "main_300.csv"
    if not args.keep_fast_slot and main_csv.is_file() and FAST_50_SAMPLE.is_file():
        want_ids = [r["req_id"] for r in io.read_jsonl(FAST_50_SAMPLE)]
        with main_csv.open("r", encoding="utf-8", newline="") as f:
            by_id = {r["req_id"]: r for r in csv.DictReader(f)}
        cols = ["req_id", "task_id", "snapshot", "t_plan_ms", "t_resp_ms", "t_model_total_ms", "token_cost"]
        with FAST_50_CSV.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols)
            w.writeheader()
            for rid in want_ids:
                assert rid in by_id, f"main_300.csv 缺 {rid}"
                w.writerow({c: by_id[rid][c] for c in cols})
        print(f"已写 {FAST_50_CSV}（50 条，投影自 {slot}/main_300.csv）")

    # 2) 更新 costs/path_costs.csv（追加/更新该模型槽位的真实模型行，不动 local-qwen3-8-27b 行）
    with COSTS_CSV.open("r", encoding="utf-8", newline="") as f:
        pc_rows = list(csv.DictReader(f))
        pc_cols = list(pc_rows[0].keys())

    m300 = summ.get("main_300", {})
    rep = summ.get("repair_40", {})
    pa = summ.get("plan_adapt_30", {})

    if m300:
        _upsert_path_cost(pc_rows, {
            "path": "full_regen", "stage": "generate", "model": slot, "concurrency": "1",
            "n": str(m300["n"]), "metric": "p50", "value_ms": f"{m300['resp_p50_ms']:.3f}",
            "measured": "backfill", "mock": "",
            "note": f"{served} 全量标定实测；resp p50={m300['resp_p50_ms']:.1f}ms; p95={m300['resp_p95_ms']:.1f}ms; mean={m300['resp_mean_ms']:.1f}ms; n={m300['n']}",
        })
        _upsert_path_cost(pc_rows, {
            "path": "plan", "stage": "generate", "model": slot, "concurrency": "1",
            "n": str(m300["n"]), "metric": "p50", "value_ms": f"{m300['plan_p50_ms']:.3f}",
            "measured": "backfill", "mock": "",
            "note": f"{served} 全量标定实测；plan p50={m300['plan_p50_ms']:.1f}ms; p95={m300['plan_p95_ms']:.1f}ms; mean={m300['plan_mean_ms']:.1f}ms; n={m300['n']}",
        })
    if rep:
        _upsert_path_cost(pc_rows, {
            "path": "partial_repair", "stage": "rewrite", "model": slot, "concurrency": "1",
            "n": str(rep["n_changed"]), "metric": "p50", "value_ms": f"{rep['local_rewrite_p50_ms']:.3f}",
            "measured": "backfill", "mock": "",
            "note": f"{served} 真实局部改写实测（非代理）；p50={rep['local_rewrite_p50_ms']:.1f}ms; p95={rep['local_rewrite_p95_ms']:.1f}ms; pass={rep['local_dual_pass_rate_pct']}%; n={rep['n_changed']}",
        })
        _upsert_path_cost(pc_rows, {
            "path": "partial_repair", "stage": "dual_verify", "model": slot, "concurrency": "1",
            "n": str(rep["n_changed"]), "metric": "p50", "value_ms": f"{rep['dual_verify_p50_ms']:.3f}",
            "measured": "backfill", "mock": "",
            "note": f"{served} 真实在线双检实测；p50={rep['dual_verify_p50_ms']:.1f}ms; p95={rep['dual_verify_p95_ms']:.1f}ms; fallback={rep['fallback_rate_pct']}%; n={rep['n_changed']}",
        })
    if pa:
        _upsert_path_cost(pc_rows, {
            "path": "plan", "stage": "adapt", "model": slot, "concurrency": "1",
            "n": str(pa["n"]), "metric": "p50", "value_ms": f"{pa['adapt_p50_ms']:.3f}",
            "measured": "backfill", "mock": "",
            "note": f"{served} 真实计划模板适配实测；p50={pa['adapt_p50_ms']:.1f}ms; rework={pa['rework_rate_pct']}%; n={pa['n']}",
        })

    with COSTS_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=pc_cols)
        w.writeheader()
        w.writerows(pc_rows)
    print(f"已更新 {COSTS_CSV}（共 {len(pc_rows)} 行）")

    # 3) 回填 costs/fallback_costs.csv 中的 plan_adapt_rework_fallback
    if not args.keep_fast_slot and pa and FALLBACK_CSV.is_file():
        with FALLBACK_CSV.open("r", encoding="utf-8", newline="") as f:
            fb_rows = list(csv.DictReader(f))
            fb_cols = list(fb_rows[0].keys())
        for r in fb_rows:
            if r["fallback_path"] == "plan_adapt_rework_fallback":
                r["n"] = str(pa["n"])
                r["p50_ms"] = f"{pa['adapt_p50_ms']:.4f}"
                r["p95_ms"] = f"{pa['adapt_p95_ms']:.4f}"
                r["mean_ms"] = f"{pa['adapt_mean_ms']:.4f}"
                r["measured"] = "backfill"
                r["mock"] = ""
                r["note"] = f"{served} 真实计划模板适配/返工回退额外开销实测（rework={pa['rework_rate_pct']}%，n={pa['n']}）"
        with FALLBACK_CSV.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fb_cols)
            w.writeheader()
            w.writerows(fb_rows)
        print(f"已回填 {FALLBACK_CSV}（消除最后一个 pending）")

    # 4) 写出 costs/model_concurrency_costs.csv（聚合所有已测模型）
    conc_cols = ["model_slot", "served_model", "concurrency", "n", "p50_ms", "p95_ms", "mean_ms", "measured", "mock", "note"]
    conc_rows: list[dict] = []
    for sub in sorted(MODELS_DIR.iterdir()):
        sp = sub / "suite_summary.json"
        if not sp.is_file():
            continue
        sdoc = io.read_json(sp)
        for ck, vals in (sdoc.get("concurrency") or {}).items():
            conc_rows.append({
                "model_slot": sdoc["model_slot"],
                "served_model": sdoc["served_model"],
                "concurrency": ck.lstrip("c"),
                "n": vals["n"],
                "p50_ms": vals["p50_ms"],
                "p95_ms": vals["p95_ms"],
                "mean_ms": vals["mean_ms"],
                "measured": "1",
                "mock": "",
                "note": f"vLLM 实测 resp 并发尾延迟（{sdoc['served_model']}）",
            })
    with MODEL_CONC_CSV.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=conc_cols)
        w.writeheader()
        w.writerows(conc_rows)
    print(f"已写 {MODEL_CONC_CSV}（{len(conc_rows)} 行）")

    # 5) 写出 costs/model_comparison.json（自动对比 v0.3.0 qwen3.8-27b 与所有新模型槽位）
    params = io.read_json(PARAMS_PATH)
    cur_ver = params.get("dataset_version", "0.9.0")
    with (ROOT / "events" / "real_calibration_300.csv").open("r", encoding="utf-8", newline="") as f:
        q_rows = list(csv.DictReader(f))
    comp = {
        "dataset_version": cur_ver,
        "models": {
            "local-qwen3-8-27b": {
                "served_model": "qwen3.8-27b (single GPU, xhigh)",
                "source": "events/real_calibration_300.csv (v0.3.0 frozen)",
                "main_300": {
                    "n": len(q_rows),
                    "plan_mean_ms": round(statistics.fmean(float(r["t_plan_ms"]) for r in q_rows), 2),
                    "resp_mean_ms": round(statistics.fmean(float(r["t_resp_ms"]) for r in q_rows), 2),
                    "total_mean_ms": round(statistics.fmean(float(r["t_plan_ms"]) + float(r["t_resp_ms"]) for r in q_rows), 2),
                    "token_total": sum(int(float(r["token_cost"])) for r in q_rows),
                },
            }
        },
    }
    for sub in sorted(MODELS_DIR.iterdir()):
        sp = sub / "suite_summary.json"
        if sp.is_file():
            sdoc = io.read_json(sp)
            comp["models"][sdoc["model_slot"]] = sdoc
    io.write_json(MODEL_COMP_JSON, comp)
    print(f"已写 {MODEL_COMP_JSON}（含 {len(comp['models'])} 个模型档案）")

    # 6) 更新 params.json 状态（不降级既有高版本号）
    if cur_ver < "0.8.0":
        params["dataset_version"] = "0.8.0"
    if not args.keep_fast_slot:
        if rep:
            params["repair_calibration"]["status"] = "measured"
            params["repair_calibration"]["model_slot"] = slot
        if m300:
            params["fast_calibration"]["status"] = "measured"
            params["fast_calibration"]["model_slot"] = slot
            params["fast_calibration"]["served_model"] = served
    suites_reg = params.setdefault("model_suites", {})
    suites_reg[slot] = {
        "served_model": served,
        "summary_path": f"embeddings/calibration/models/{slot}/suite_summary.json",
        "status": "measured",
    }
    io.write_json(PARAMS_PATH, params)
    print(f"已更新 {PARAMS_PATH}（version={params['dataset_version']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
