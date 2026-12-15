"""Read the fifth-draft results. Optional --feedback runs six local replays in memory."""
import argparse
import csv
import json
import sys
from collections import Counter
from contextlib import nullcontext
from decimal import Decimal as Num
from pathlib import Path
from statistics import mean, median
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
V5 = ROOT / "sim/results/v5_ch1"
RUNS = ROOT / "dataset/darp_eval/exp3_multiscene/runs"
FULL, BASE, REPLAY = "Full-Reexec", "DepGraph-Base", "DARP"
ARMS = (FULL, BASE, REPLAY)
ROUNDS = (1, 2, 3)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def feedback_check():
    """Preserve the similarity prior and hard guard. Disable only feedback writes."""
    sys.path.insert(0, str(ROOT))
    from sim.online_cluster import RiskGateC1
    from sim.run_v5_experiments import (
        V12_DIR, V4_LOCK, TEST_STREAMS, DatasetBundle, SimConfig,
        load_cost_profile, run_simulation, _extract_exp1_row,
    )

    reference = read(V5 / "summary_report.json")["exp1_unrounded_rows"]
    lock = read(V4_LOCK)
    hp = lock["locked_hyperparams"]
    key = "gemma-4-26b-a4b|gpu_100k"
    cost = load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")
    config = dict(
        model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
        capacity_tier=0.25, c2_policy="route_y_c2", c3_policy="lazy_ondemand",
        tau_cls=hp["tau_cls"], decay_gamma=hp["decay_gamma"],
        bg_queue_mode="preemptible_idle", use_queue_c4=True,
        arrival_compression=float(lock["operational_compression"]),
        d_slo_ms=float(lock["d_slo_ms_by_profile"][key]),
        fixed_eval_window_s=float(lock["fixed_eval_window_s"]),
        snapshot_boundaries_s=tuple(lock["snapshot_boundaries_s"]),
        budget_rate_ms_per_s=float(hp["budget_rate_ms_per_s_by_profile"][key]),
        bucket_cap_ms=float(hp["round_budget_ms_by_profile"][key]),
        seed=42, c1_mode="lightweight_feedback_v5",
    )
    fields = (
        "unsafe_reuses", "silent_stale_hits", "resp_exact_hits", "resp_sem_hits",
        "resp_sem_tp", "good_requests", "fg_mean_ms_exact", "fg_p95_ms_exact",
        "accuracy_pct_exact", "delta_acc_ucb_pct_exact", "feedback_total_flips",
    )
    dataset = DatasetBundle(V12_DIR)
    print("feedback", *fields)
    for stream in TEST_STREAMS:
        for enabled in (True, False):
            context = nullcontext() if enabled else patch.object(
                RiskGateC1, "record_feedback", new=lambda *args, **kwargs: None
            )
            with context:
                result = run_simulation(dataset, SimConfig(stream_name=stream, **config), cost=cost)
            row = _extract_exp1_row(result, "v5_lightweight_feedback", cost.repair_gold_acc_full * 100)
            if enabled:
                ref = next(x for x in reference if x["stream"] == stream and x["strategy"] == row["strategy"])
                diff = [k for k in fields if abs(row[k] - ref[k]) > 1e-6]
                if diff:
                    raise ValueError((stream, "formal replay drift", diff))
            elif row["feedback_total_flips"]:
                raise ValueError("Prior-only replay differs from the prior-only decision.")
            print(stream, enabled, *(row[k] for k in fields), flush=True)


def scheduler():
    with (V5 / "exp2_summary.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for policy in sorted({r["policy"] for r in rows}):
        group = [r for r in rows if r["policy"] == policy]
        if len(group) != 3 or any(int(r["peak_total_bytes"]) > int(r["budget_bytes"]) for r in group):
            raise ValueError(policy)
        values = [mean(Num(r[k]) for r in group) for k in
                  ("fg_mean_ms", "accuracy_pct", "mgmt_overhead_ms_total")]
        calls = sum(int(r[k]) for r in group for k in
                    ("plan_llm_calls", "rag_calls", "act_calls", "resp_llm_calls"))
        print(policy, "ms, accuracy %, management ms/req, calls",
              round(values[0], 3), round(values[1], 3), round(values[2] / 15000, 4), calls)


def replay():
    def records(relative):
        return [json.loads(line, parse_float=Num)
                for line in (RUNS / relative).read_text(encoding="utf-8").splitlines() if line.strip()]

    runs = records("live_162_gemma26b_fp8/runs.jsonl")
    short = records("short_24_gemma26b_fp8/short_streams_runs.jsonl")
    profile = next(p for p in read(ROOT / "dataset/costs/deployment_profiles.json")["profiles"]
                   if p["id"] == "P3_fast_modern_rag_prod_act")
    rag, sql = (Num(str(profile[k + "_stage"]["p50_ms"])) for k in ("rag", "act"))
    data = {(r["event_id"], r["arm"], r["round"]): r for r in runs}
    if len(data) != 162 or len(runs) != 162 or len(short) != 24:
        raise ValueError("Unexpected run count")

    def project(r, retrieve=rag):
        stream = "stream_id" in r
        prefixes = ("target_", "competing_") if stream else ("",)
        return r["stream_total_wall_ms" if stream else "wall_ms"] + sum(
            price * r[p + k + "_calls"] - r[p + "local_" + k + "_ms"]
            for p in prefixes for k, price in (("rag", retrieve), ("sql", sql))
        )

    def calls(events, arm, field="total_calls"):
        return sum(data[e, arm, i][field] for e in events for i in ROUNDS)

    for required in ((), (BASE, REPLAY), ARMS):
        events = [e for e in sorted({r["event_id"] for r in runs})
                  if all(data[e, a, i]["quality_pass"] for a in required for i in ROUNDS)]
        print("events", len(events), "required", required)
        for a in ARMS:
            print(a, "total, RAG, SQL, LLM", *(calls(events, a, k)
                  for k in ("total_calls", "rag_calls", "sql_calls", "llm_calls")))
        for price in (rag, Num(213)):
            cost = [mean(median(project(data[e, a, i], price) for i in ROUNDS)
                         for e in events) for a in ARMS]
            print("RAG cost", price, "projected ms", *(round(t, 2) for t in cost),
                  "saving vs base %", round(100 * (1 - cost[2] / cost[1]), 3))
        for rounds in ((1,), (2,), (3,), (2, 3)):
            diff = [data[e, REPLAY, i]["wall_ms"] - data[e, BASE, i]["wall_ms"]
                    for e in events for i in rounds]
            print(rounds, "median/mean ms, wins/pairs", median(diff), round(mean(diff), 3),
                  sum(d < 0 for d in diff), len(diff))
        savings = Counter()
        task = {e: read(RUNS.parent / "events" / (e + ".json"))["online_visible"]["task_id"]
                for e in events}
        for e in events:
            savings[task[e]] += calls([e], BASE) - calls([e], REPLAY)
        print("saved calls by task", dict(savings))
        for omit in sorted(savings):
            subset = [e for e in events if task[e] != omit]
            print("omit", omit, "saving %", round(100 * (1 - calls(subset, REPLAY) / calls(subset, BASE)), 2))

    common = []
    for stream in sorted({r["stream_id"] for r in short}):
        group = [r for r in short if r["stream_id"] == stream]
        passes = lambda r: r["target_quality_pass"] and r["competing_quality_pass"]
        if all(map(passes, group)):
            common.append(stream)
        for policy in sorted({r["retention_strategy"] for r in group}):
            rows = [r for r in group if r["retention_strategy"] == policy]
            print(stream, policy, "passes, wall, projected", sum(map(passes, rows)),
                  median(r["stream_total_wall_ms"] for r in rows), median(map(project, rows)))
    print("common short streams", common)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--feedback", action="store_true", help="Also run paired in-memory simulations")
    args = parser.parse_args()
    scheduler()
    replay()
    if args.feedback:
        feedback_check()
