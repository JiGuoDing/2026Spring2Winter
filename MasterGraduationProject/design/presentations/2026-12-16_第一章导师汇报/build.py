"""Build the Chapter 1 advisor deck: read source CSV/JSON (read-only), inject data into template.html, write index.html."""
import csv, json, collections, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = pathlib.Path(__file__).resolve().parent


def rows(p):
    with open(ROOT / p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_data():
    data = {}
    # Experiment 1 (table 1-1): per-100-request metrics, mean over three streams
    r = rows("sim/results/v5_ch1/exp1_table1_1.csv")
    g = collections.defaultdict(list)
    for x in r:
        g[x["strategy"]].append(x)
    names = {
        "v4_exact_only": "精确匹配",
        "v4_ungated_semantic": "宽松语义召回",
        "v4_fixed_cosine": "固定高阈值 0.95",
        "v4_route_y_c1": "原版完整门控",
        "v5_structure_only": "仅结构校验",
        "v5_lightweight_feedback": "结构校验加轻量反馈（本文）",
    }
    exp1 = []
    for k, label in names.items():
        v = g[k]
        n = len(v)
        m = lambda c: sum(float(a[c]) for a in v) / n
        exp1.append({
            "key": k, "label": label,
            "safe": m("safe_reuse_per100"), "misuse": m("total_misuse_per100"),
            "silent": m("silent_stale_per100"), "acc": m("accuracy_pct"),
            "mean": m("fg_mean_ms"), "p95": m("fg_p95_ms"),
        })
    data["exp1"] = exp1

    # Experiment 2 (GDSF baseline): pooled rows
    s = rows("sim/results/v5_gdsf/summary.csv")
    pol = {
        "unified_lru_v5": "统一池 最近最少使用",
        "fixed_gdsf_avoided": "固定分区 改进 GDSF",
        "unified_gdsf_cover": "统一池 覆盖包 GDSF（基线）",
        "unified_gdsf_global": "仅改工具全局均值",
        "unified_gdsf_group": "仅改工具难度分组均值",
        "unified_gdsf_residual": "仅改回答成本",
        "unified_gdsf_avoided": "统一池 改进 GDSF（完整）",
    }
    exp2 = []
    for k, label in pol.items():
        tot = [x for x in s if x["policy"] == k and x["stream"] == "all"][0]
        per = {x["stream"]: float(x["mean_ms"]) for x in s if x["policy"] == k and x["stream"] != "all"}
        exp2.append({
            "key": k, "label": label,
            "mean": float(tot["mean_ms"]), "p95": float(tot["pooled_p95"]), "p99": float(tot["pooled_p99"]),
            "acc": float(tot["accuracy_pct"]), "unsafe": float(tot["unsafe_pct"]),
            "unsafe_n": int(tot["unsafe"]), "mgmt": float(tot["mgmt_ms"]),
            "plan": int(tot["plan_llm_calls"]), "rag": int(tot["rag_calls"]),
            "act": int(tot["act_calls"]), "resp": int(tot["resp_llm_calls"]),
            "streams": per,
        })
    data["exp2"] = exp2

    # Budget lock
    bl = json.load(open(ROOT / "sim/results/v5_ch1/v5_budget_lock.json", encoding="utf-8"))
    data["budget"] = {"bytes": bl["budget_bytes"], "peak": bl["peak_live_total_bytes"],
                      "pool_peak": bl["peak_live_pool_bytes"], "fixed": bl["fixed_pool_quotas_bytes"]}

    # Experiment 3
    c = rows("dataset/darp_eval/exp3_multiscene/runs/controlled_01/table1_2_controlled.csv")
    data["exp3_controlled"] = {k: sum(int(x[k]) for x in c) for k in ("full_calls", "base_calls", "strong_calls", "darp_calls")}
    ls = rows("dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv")
    data["exp3_live"] = {
        "pass": {k: sum(int(x[k]) for x in ls) for k in ("full_pass_cnt", "base_pass_cnt", "darp_pass_cnt")},
        "med_calls_sum": {k: sum(float(x[k]) for x in ls) for k in ("full_med_calls", "base_med_calls", "darp_med_calls")},
    }
    pp = rows("dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv")
    n = len(pp)
    data["exp3_prod"] = {k: sum(float(x[k]) for x in pp) / n for k in
                         ("p3_p50_full_med_ms", "p3_p50_base_med_ms", "p3_p50_darp_med_ms")}
    data["exp3_events"] = n
    return data


def main():
    data = build_data()
    tpl = (OUT / "template.html").read_text(encoding="utf-8")
    html = tpl.replace("/*DATA*/", "const DATA = " + json.dumps(data, ensure_ascii=False) + ";")
    (OUT / "index.html").write_text(html, encoding="utf-8")
    (OUT / "build_data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("built", len(html), "bytes")


if __name__ == "__main__":
    sys.exit(main())
