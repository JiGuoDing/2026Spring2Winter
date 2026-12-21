"""Reproduce experiment one without overwriting previous batches. Run as a module."""
import argparse
import csv
import gzip
import hashlib
import json
import platform
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from .contracts import load_cost_profile, parse_iso_ts
from .c4_queue_and_runner import DatasetBundle, SimConfig, run_simulation
from .run_v5_experiments import V4_LOCK, V4_MODES, V12_DIR, TEST_STREAMS, _extract_exp1_row
from .safe_reuse import DAY, ReusePolicy

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "sim/results/v5_safe_reuse"
VAL = "v1_val_2"
BASE = "v5_lightweight_feedback"
MODE = "lightweight_feedback_v5"
LEGACY = {**{"v4_" + m: m for m in V4_MODES}, "v5_structure_only": "structure_only_v5", BASE: MODE}
GRID = (0.25, 0.5, 0.75, 1, 1.25, 1.5, 2, 2.5, 3, 4, 6, 8)
REFERENCES = {"adaptive": BASE, "adaptive_60_cap": "fixed60", "adaptive_120_cap": "fixed120"}
TRACE = ("req_id", "kind", "source", "unsafe", "stale", "accurate", "fg_ms")


def settings():
    lock = json.loads(V4_LOCK.read_bytes())
    hp = lock["locked_hyperparams"]
    key = "gemma-4-26b-a4b|gpu_100k"
    return dict(
        model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
        capacity_tier=0.25, c2_policy="route_y_c2", c3_policy="lazy_ondemand",
        tau_cls=hp["tau_cls"], decay_gamma=hp["decay_gamma"],
        bg_queue_mode="preemptible_idle", use_queue_c4=True,
        arrival_compression=float(lock["operational_compression"]),
        d_slo_ms=float(lock["d_slo_ms_by_profile"][key]),
        fixed_eval_window_s=float(lock["fixed_eval_window_s"]),
        snapshot_boundaries_s=tuple(lock["snapshot_boundaries_s"]),
        budget_rate_ms_per_s=float(hp["budget_rate_ms_per_s_by_profile"][key]),
        bucket_cap_ms=float(hp["round_budget_ms_by_profile"][key]), seed=42,
    )


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False, allow_nan=False)


def write_rows(path, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def fingerprint():
    paths = [V4_LOCK, V12_DIR / "query_embeddings_v1.npz"]
    for s in (VAL, *TEST_STREAMS):
        paths.extend([V12_DIR / f"streams/{s}.jsonl", V12_DIR / f"updates/{s}_updates.jsonl"])
    paths.extend(ROOT / "sim" / (p + ".py") for p in (
        "contracts", "online_cluster", "safe_reuse", "c4_queue_and_runner", "set_scheduler",
        "maintenance", "run_v5_experiments", "run_safe_reuse"))
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def history():
    with (V12_DIR / f"streams/{VAL}.jsonl").open(encoding="utf-8") as f:
        start = parse_iso_ts(json.loads(next(f))["timestamp"])
    updates = (V12_DIR / f"updates/{VAL}_updates.jsonl").read_bytes().splitlines()
    counts = Counter(u["domain"] for u in map(json.loads, updates)
                     if start <= parse_iso_ts(u["timestamp"]) < start + DAY)
    return start + DAY, tuple(sorted(counts.items()))


def choose(rows, reference):
    cap = next(r["unsafe_reuses"] for r in rows if r["strategy"] == reference)
    valid = [r for r in rows if r["budget"] is not None and r["unsafe_reuses"] <= cap]
    if not valid:
        raise ValueError(f"No admissible validation budget for {reference}")
    return min(valid, key=lambda r: (-r["safe"], r["unsafe_reuses"], r["budget"]))["budget"]


@lru_cache(maxsize=1)
def resources():
    return DatasetBundle(V12_DIR), load_cost_profile("gemma-4-26b-a4b", "gpu_100k", "prod_c1")


def replay(job):
    dest, stream, name, policy, cut = job
    bundle, cost = resources()
    cfg = SimConfig(stream_name=stream, c1_mode=LEGACY.get(name, MODE), **settings())
    rows = bundle.get_stream(stream)
    if stream == VAL:
        rows = [r for r in rows if parse_iso_ts(r["timestamp"]) >= cut]
    trace = []
    result = run_simulation(bundle, cfg, cost=cost, raws_override=rows,
                            reuse_policy=policy, outcomes=trace)
    label = BASE if cfg.c1_mode == MODE else name
    row = _extract_exp1_row(result, label, cost.repair_gold_acc_full * 100)
    row.update(strategy=name, safe=row["resp_exact_hits"] + row["resp_sem_hits"] - row["unsafe_reuses"],
               subject=bool(policy and policy.subject), ttl_minutes=policy.ttl_minutes if policy else None,
               budget=policy.budget if policy else None)
    if len(trace) != len(rows) or row["known_stale_hits"]:
        raise ValueError((stream, name, "incomplete trace or known-stale reuse"))
    stem = dest / "runs" / f"{stream}__{name}"
    with gzip.open(str(stem) + ".csv.gz", "xt", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(TRACE)
        writer.writerows(trace)
    write_json(Path(str(stem) + ".json"), dict(row=row, config=asdict(cfg),
               policy=asdict(policy) if policy else None, metrics=result))
    return row


def batch(pool, jobs, path):
    rows = []
    for r in pool.map(replay, jobs):
        print(r["stream"], r["strategy"], r["safe"], r["unsafe_reuses"], flush=True)
        rows.append(r)
    write_rows(path, rows)
    return rows


def run(dest, workers):
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "runs").mkdir()
    cut, daily = history()
    inputs = fingerprint()
    fixed = {f"fixed{m}": ReusePolicy(subject=True, ttl_minutes=m) for m in (60, 120)}
    validation = {BASE: None, **fixed}
    for b in GRID:
        validation[f"grid_{int(b * 100)}"] = ReusePolicy(True, budget=b, daily_counts=daily)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = batch(pool, [(dest, VAL, k, p, cut) for k, p in validation.items()], dest / "validation.csv")
        selected = {name: choose(rows, ref) for name, ref in REFERENCES.items()}
        policies = {k: None for k in LEGACY}
        policies.update(subject_only=ReusePolicy(True), age60=ReusePolicy(ttl_minutes=60),
                        age120=ReusePolicy(ttl_minutes=120), **fixed)
        for name, b in selected.items():
            policies[name] = ReusePolicy(True, budget=b, daily_counts=daily)
        policies["exposure_only"] = ReusePolicy(budget=selected["adaptive"], daily_counts=daily)
        write_json(dest / "lock.json", dict(inputs=inputs, python=platform.python_version(),
                   numpy=np.__version__, daily_counts=dict(daily), cut=cut, grid=GRID,
                   references=REFERENCES, selected=selected, settings=settings(),
                   policies={k: asdict(v) if v else None for k, v in policies.items()}))
        print("LOCK", selected, flush=True)
        jobs = [(dest, stream, k, p, cut) for stream in TEST_STREAMS for k, p in policies.items()]
        batch(pool, jobs, dest / "test.csv")
    if inputs != fingerprint():
        raise RuntimeError("Inputs changed during replay")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New directory, no overwrites")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    run(args.out.resolve(), args.workers)
