"""Experiment two with frozen adaptive answer reuse. Always use a new output directory."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import os
import platform
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import contracts
from .run_safe_reuse import DEFAULT as EXP1, ROOT, TRACE, VAL, fingerprint, write_json
from .run_v5_experiments import DatasetBundle, TEST_STREAMS, V12_DIR, V4_LOCK
from .run_v5_gdsf import FORMAL, OUT as HISTORY, POLICIES
from .safe_reuse import ReusePolicy
from .unified_byte_scheduler import calibrate_v5_byte_budget, run_v5_byte_simulation

DEFAULT = HISTORY.with_name("v5_gdsf_adaptive")
CASES = ("recalibrated", "original_bytes")
EVENT_COLUMNS = ("plan", "rag", "act", "llm_wait_ms", "act_wait_ms", "plan_ms", "rag_ms", "act_ms", "resp_ms")
CALLS = ("plan_llm_calls", "rag_calls", "act_calls", "resp_llm_calls")


def now():
    return datetime.now(timezone.utc).isoformat()


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory():
    inputs = fingerprint()
    paths = [EXP1 / "lock.json", EXP1 / "audit.json", FORMAL / "v5_budget_lock.json",
             HISTORY / "summary.csv", Path(__file__), ROOT / "sim/gdsf.py",
             ROOT / "sim/unified_byte_scheduler.py", ROOT / "sim/run_v5_gdsf.py",
             contracts.ACT_PROD_300_JSONL, contracts.MODEL_CONC_CSV, contracts.MODEL_CMP_PATH,
             contracts.ACT_PROD_CSV, contracts.SPLIT_CONTRACT_PATH, contracts.ACT_PLAN_POOL_PATH]
    inputs.update({p.relative_to(ROOT).as_posix(): digest(p) for p in paths})
    return inputs


def gate(meta):
    policy = meta["policies"]["adaptive"]
    if not (policy["subject"] and policy["ttl_minutes"] is None and
            policy["budget"] == meta["selected"]["adaptive"] == 1.5 and
            dict(policy["daily_counts"]) == meta["daily_counts"]):
        raise ValueError("Unexpected experiment-one policy")
    return ReusePolicy(True, budget=policy["budget"],
                       daily_counts=tuple(sorted(meta["daily_counts"].items())))


def write_trace(path, trace, order, stages=None):
    records = {t[0]: t for t in trace}
    if len(records) != len(trace) or len(records) != len(order) or set(records) != set(order):
        raise ValueError("Incomplete request set")
    if stages is not None and stages.keys() != {i for i, t in records.items() if t[1] == "miss"}:
        raise ValueError("Stage events do not match response misses")
    with gzip.open(path, "xt", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(TRACE + (EVENT_COLUMNS if stages is not None else ()))
        for i in order:
            extra = () if stages is None else stages.get(i, (0,) * len(EVENT_COLUMNS))
            writer.writerow(records[i] + extra)


def calibrate(dest):
    start = now()
    hashes = inventory()
    exp1 = read(EXP1 / "lock.json")
    if read(EXP1 / "audit.json")["status"] != "PASS" or any(
            hashes[k] != v for k, v in exp1["inputs"].items()):
        raise ValueError("Experiment-one source or input drift")
    policy = gate(exp1)
    old = read(FORMAL / "v5_budget_lock.json")
    if old["budget_bytes"] != 1064695 or old["budget_fraction"] != .25:
        raise ValueError("Unexpected original budget")
    bundle = DatasetBundle(V12_DIR)
    slo = read(V4_LOCK)["d_slo_ms_by_profile"]["gemma-4-26b-a4b|gpu_100k"]
    order = [r["req_id"] for r in bundle.get_stream(VAL)]
    for name, gate_config in (("legacy", None), ("adaptive", policy)):
        trace = []
        result = calibrate_v5_byte_budget(bundle, reuse_policy=gate_config, calibration_trace=trace,
                                          d_slo_ms=slo, budget_fraction=.25)
        write_trace(dest / f"validation_{name}.csv.gz", trace, order)
        write_json(dest / f"validation_{name}.json", result)
        print("CALIBRATION", name, result["peak_live_total_bytes"], result["budget_bytes"],
              result["fixed_pool_quotas_bytes"], flush=True)
        if name == "legacy" and any(result[k] != old[k] for k in result):
            raise ValueError("Legacy calibration diverged")
    original = {k: old[k] for k in ("budget_bytes", "fixed_pool_quotas_bytes")}
    lock = dict(start=start, frozen=now(), inputs=hashes, python=platform.python_version(),
                numpy=np.__version__, hash_seed=os.environ.get("PYTHONHASHSEED"),
                validation=VAL, seed=42, slo=slo, streams=TEST_STREAMS, strategies=POLICIES,
                reuse=exp1["policies"]["adaptive"], budgets={CASES[0]: result, CASES[1]: original})
    if hashes != inventory():
        raise ValueError("Input drift during calibration")
    write_json(dest / "lock.json", lock)


def replay_stream(job):
    dest, stream = job
    lock = read(dest / "lock.json")
    policy = gate(read(EXP1 / "lock.json"))
    bundle = DatasetBundle(V12_DIR)
    order = [r["req_id"] for r in bundle.get_stream(stream)]
    if len(order) != 15000 or len(bundle.get_updates(stream)) != 200:
        raise ValueError(stream)
    for case in CASES:
        budget = lock["budgets"][case]
        for label in POLICIES:
            start = now()
            path = dest / case / f"{stream}_{label}"
            trace, stages = [], {}
            r = run_v5_byte_simulation(
                bundle, stream_name=stream, policy=label, budget_lock=budget,
                model_slot="gemma-4-26b-a4b", rag_mode="gpu_100k", act_mode="prod_c1",
                seed=42, d_slo_ms=lock["slo"], enable_shadow_audit=False,
                reuse_policy=policy, outcomes=trace, call_trace=stages)
            if r["peak_total_bytes"] > budget["budget_bytes"] or r["known_stale_hit_rate_pct"]:
                raise ValueError((stream, label, "capacity or known stale"))
            if label.startswith("fixed_") and any(r["peak_pool_bytes"][k] > size
                    for k, size in budget["fixed_pool_quotas_bytes"].items()):
                raise ValueError("Fixed pool overflow")
            counts = [sum(x[j] for x in stages.values()) for j in range(3)] + [len(stages)]
            if dict(zip(CALLS, counts)) != r["calls"]:
                raise ValueError("Call conservation failed")
            write_trace(path.with_suffix(".csv.gz"), trace, order, stages)
            r.update(start=start, end=now(), seed=42, updates=200, slo_ms=lock["slo"],
                     case=case, reuse=lock["reuse"], shadow_enabled=False,
                     fg_sum_ms=math.fsum(t[-1] for t in trace), unsafe=sum(t[3] for t in trace),
                     stale=sum(t[4] for t in trace), correct=sum(t[5] for t in trace))
            write_json(path.with_suffix(".json"), r)
            print(case, stream, label, r["fg_mean_ms"], r["unsafe"], flush=True)


def run(dest, workers):
    if not __debug__ or os.environ.get("PYTHONHASHSEED") != "0":
        raise ValueError("Use assertions and PYTHONHASHSEED=0")
    dest.mkdir(parents=True, exist_ok=False)
    for case in CASES:
        (dest / case).mkdir()
    calibrate(dest)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(replay_stream, [(dest, stream) for stream in TEST_STREAMS]))
    if read(dest / "lock.json")["inputs"] != inventory():
        raise RuntimeError("Inputs changed during experiment")
    write_json(dest / "completion.json", dict(end=now(), workers=workers, runs=42))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", default=3, type=int)
    args = parser.parse_args()
    run(args.out.resolve(), args.workers)
