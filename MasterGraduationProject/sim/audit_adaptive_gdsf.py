"""Read-only cross-check of the two adaptive byte-budget batches. --export writes new tables."""
import argparse
import csv
import gzip
import json
from pathlib import Path
import math
from collections import Counter
from statistics import fmean

import numpy as np

from .audit_safe_reuse import check_trace, inputs, require, table
from .run_safe_reuse import write_rows, write_json
from .run_adaptive_gdsf import (
    DEFAULT, FORMAL, EXP1, VAL, V12_DIR, TEST_STREAMS, CASES, POLICIES,
    CALLS, EVENT_COLUMNS, inventory, read, digest, gate,
)

FULL = "unified_gdsf_avoided"
COVER = "unified_gdsf_cover"
FIXED = "fixed_gdsf_avoided"
COMPARISONS = [(FULL, ref) for ref in (FIXED, COVER, "unified_gdsf_group",
                 "unified_gdsf_residual", "unified_gdsf_global", "unified_lru_v5")]


def pct(times, p):
    return sorted(times)[round(p / 100 * (len(times) - 1))]


def calibration(dest, lock):
    require(lock["inputs"] == inventory(), "Sources, cost inputs or previous results changed")
    old = read(FORMAL / "v5_budget_lock.json")
    val = read(dest / "validation_adaptive.json")
    require(lock["budgets"]["recalibrated"] == val, "Calibration lock")
    require(all(old[k] == v for k, v in read(dest / "validation_legacy.json").items()), "Legacy peak")
    require(all(old[k] == v for k, v in lock["budgets"]["original_bytes"].items()), "Original quotas")
    require(lock["reuse"] == read(EXP1 / "lock.json")["policies"]["adaptive"], "Gate drift")
    require(read(dest / "completion.json")["runs"] == len(CASES)*len(POLICIES)*len(TEST_STREAMS), "Runs")
    for key, r in (("legacy", old), ("adaptive", val)):
        require(r["validation_stream"] == VAL and r["budget_fraction"] == .25, "Validation basis")
        peak = r["peak_live_pool_bytes"]
        cap = round(r["peak_live_total_bytes"] / 4)
        total = sum(peak.values())
        require(max(peak.values()) <= r["peak_live_total_bytes"] <= total, "Peak")
        quotas = {k: x * cap // total for k, x in peak.items()}
        for k in sorted(peak, key=lambda k: (peak[k]*cap % total, k), reverse=True)[:cap-sum(quotas.values())]:
            quotas[k] += 1
        require(cap == r["budget_bytes"] and quotas == r["fixed_pool_quotas_bytes"], key)
        with gzip.open(dest / f"validation_{key}.csv.gz", "rt", encoding="utf-8") as f:
            ids = [v["req_id"] for v in csv.DictReader(f)]
        require(ids == [json.loads(line)["req_id"] for line in
                        (V12_DIR / f"streams/{VAL}.jsonl").read_bytes().splitlines()], key)


def collect_one(dest, case, s, label, lock, data, version, embeddings):
    path = dest / case / f"{s}_{label}.json"
    r = read(path)
    b = lock["budgets"][case]
    require((r["case"], r["stream"], r["policy"], r["n_requests"], r["seed"], r["updates"],
             r["slo_ms"], r["reuse"], r["shadow_enabled"]) ==
            (case, s, label, 15000, 42, 200, 6738.67, lock["reuse"], False), path)
    require(lock["frozen"] <= r["start"] <= r["end"], path)
    require(sum(r["final_pool_bytes"].values()) == r["final_total_bytes"] <=
            r["peak_total_bytes"] <= r["budget_bytes"] == b["budget_bytes"], path)
    for k, cap in b["fixed_pool_quotas_bytes"].items():
        limit = cap if label == FIXED else b["budget_bytes"]
        require(0 <= r["final_pool_bytes"][k] <= r["peak_pool_bytes"][k] <= limit, (path, k))
    trace = path.with_suffix(".csv.gz")
    with gzip.open(trace, "rt", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    require([t["req_id"] for t in rows] == list(data), path)
    times = [float(t["fg_ms"]) for t in rows]
    kinds = Counter(t["kind"] for t in rows)
    sem_ok = sum(t["kind"] == "semantic" and t["unsafe"] == "0" for t in rows)
    require(math.fsum(times) == r["fg_sum_ms"] and round(fmean(times), 2) == r["fg_mean_ms"] and
            round(pct(times, 95), 2) == r["fg_p95_ms"] and round(pct(times, 50), 2) == r["fg_p50_ms"], path)
    for field, value, digits in (("accuracy_pct", r["correct"], 3), ("unsafe_reuse_rate_pct", r["unsafe"], 4),
                                  ("silent_stale_hit_rate_pct", r["stale"], 4),
                                  ("resp_exact_hit_rate_pct", kinds["exact"], 3),
                                  ("resp_sem_hit_rate_pct", kinds["semantic"], 3)):
        require(round(value*100 / 15000, digits) == r[field], (path, field))
    require(r["known_stale_hit_rate_pct"] == 0, path)
    safe = len(times) - kinds["miss"] - r["unsafe"]
    expected = dict(c1_mode="lightweight_feedback_v5", subject=True, budget=lock["reuse"]["budget"],
                    ttl_minutes=None, n_requests=len(rows), known_stale_hits=0, good_requests=r["correct"],
                    resp_exact_hits=kinds["exact"], resp_sem_hits=kinds["semantic"], resp_sem_tp=sem_ok,
                    safe=safe, unsafe_reuses=r["unsafe"], silent_stale_hits=r["stale"],
                    accuracy_pct_exact=r["correct"]*100/len(times), fg_mean_ms_exact=fmean(times),
                    fg_p95_ms_exact=pct(times, 95))
    paired, groups, mismatch = check_trace(trace, expected, data, version,
                                            dict(lock["reuse"]["daily_counts"]), embeddings)
    marks = np.array([[float(t[k]) for k in EVENT_COLUMNS] for t in rows])
    miss = np.array([t["kind"] == "miss" for t in rows])
    require(np.all(marks >= -1e-7) and np.all(marks[~miss] == 0), path)
    require(np.isin(marks[:, :3], [0, 1]).all(), path)
    require(np.allclose(marks[miss, 5:].sum(axis=1), np.array(times)[miss], rtol=0, atol=1e-6),
            (path, "Stage time"))
    for t in rows:
        if t["source"]:
            src = data[t["source"]]
            idx = src["order"]
            require(src["ts"] + times[idx]/1000 <= data[t["req_id"]]["ts"] + 1e-7, (path, "writeback"))
    counts = [int(x) for x in marks[:, :3].sum(axis=0)] + [kinds["miss"]]
    require(dict(zip(CALLS, counts)) == r["calls"], (path, "Stage counts"))
    for i, k in enumerate(("llm_queue_wait_mean_ms", "act_queue_wait_mean_ms")):
        require(round(fmean(marks[:, i+3]), 2) == r[k], (path, k))
    if label != "unified_lru_v5":
        require(r["gdsf_checks"]["hits_resp"] == 15000 - kinds["miss"], path)
    per_request = np.column_stack((times, paired, marks[:, :3], miss))
    r["counts"] = dict(safe=safe, exact=kinds["exact"], semantic=kinds["semantic"], mismatch=mismatch)
    r["durations"] = dict(zip(EVENT_COLUMNS[3:], marks[:, 3:].sum(axis=0).tolist()))
    r["durations"]["direct_ms"] = math.fsum(np.array(times)[~miss])
    return r, per_request, groups


def summarize(case, policy, runs, matrix):
    n = len(matrix)
    times = matrix[:, 0].tolist()
    safe, unsafe = (int(x) for x in matrix[:, 1:3].sum(axis=0))
    row = dict(case=case, policy=policy, stream="all" if len(runs)>1 else runs[0]["stream"], n=n,
               budget_bytes=runs[0]["budget_bytes"], mean_ms=fmean(times), pooled_p95=pct(times, 95),
               pooled_p99=pct(times, 99), correct=sum(r["correct"] for r in runs),
               **{k: sum(r["counts"][k] for r in runs) for k in runs[0]["counts"]},
               unsafe=unsafe, stale=sum(r["stale"] for r in runs), known_stale=0,
               safe_per100=safe*100/n, unsafe_per100=unsafe*100/n,
               mgmt_ms=sum(r["scheduler_mgmt"]["mgmt_overhead_ms_total"] for r in runs)/n,
               **{k: sum(r["calls"][k] for r in runs) for k in CALLS},
               **{k: sum(r["durations"][k] for r in runs)/n for k in runs[0]["durations"]},
               peak_bytes=max(r["peak_total_bytes"] for r in runs))
    for k in ("resp", "plan", "act", "rag"):
        row["peak_"+k] = max(r["peak_pool_bytes"][k] for r in runs)
        row["final_"+k+"_mean"] = fmean(r["final_pool_bytes"][k] for r in runs)
    row["accuracy_pct"] = row["correct"]*100/n
    require(abs(sum(row[k] for k in (*EVENT_COLUMNS[5:], "direct_ms"))-row["mean_ms"]) < 1e-5, policy)
    return row

def intervals(case, arrays):
    rows = []
    for target, ref in COMPARISONS:
        diffs = np.stack([arrays[ref, s] - arrays[target, s] for s in TEST_STREAMS])
        for m in (50, 500, 1500):
            rng = np.random.default_rng(42)
            k = 15000 // m
            samples = np.zeros((10000, 3))
            for series in diffs[:, :, :3].reshape(3, k, m, 3).mean(axis=2):
                # Sample aligned, contiguous request blocks within each stream.
                weights = rng.multinomial(k, np.full(k, 1/k), size=10000)
                samples += weights @ series / (k * len(TEST_STREAMS))
            samples[:, 1:] *= 100
            bounds = np.quantile(samples, [.025, .975], axis=0)
            for j, metric in enumerate(("mean_ms", "safe_per100", "unsafe_per100")):
                rows.append(dict(case=case, reference=ref, target=target, block=m, metric=metric,
                                 ref_minus_target=float(diffs[:, :, j].mean()) * (100 if j else 1),
                                 low=float(bounds[0, j]), high=float(bounds[1, j])))
    return rows


def comparisons(rows, historical):
    out = []
    def compare(name, a, b):
        record = dict(contrast=name, reference=a["policy"], target=b["policy"],
                      saved_pct=(1-b["mean_ms"]/a["mean_ms"])*100)
        for k in ("mean_ms", "pooled_p95", "unsafe", "correct", *CALLS, "mgmt_ms"):
            record["target_minus_ref_"+k] = b[k]-a[k]
        out.append(record)
    for case in CASES:
        for target, ref in COMPARISONS:
            compare(case, rows[case, ref], rows[case, target])
    for policy in POLICIES:
        old_bytes = rows["original_bytes", policy]
        compare("gate_at_old_bytes", historical[policy], old_bytes)
        compare("budget_under_new_gate", old_bytes, rows["recalibrated", policy])
    return out


def audit(dest):
    from .audit_v5_gdsf import verify as verify_historical
    history = verify_historical()
    lock = read(dest / "lock.json")
    calibration(dest, lock)
    daily = dict(gate(read(EXP1 / "lock.json")).daily_counts)
    with np.load(V12_DIR / "query_embeddings_v1.npz", allow_pickle=False) as z:
        embeddings = dict(zip(z["query_texts"].tolist(), z["embeddings"].astype(np.float32)))
    summaries, by_group, intervals_all = [], [], []
    loaded, arrays, pooled = {}, {case: {} for case in CASES}, {}
    for s in TEST_STREAMS:
        data, version = inputs(s, 0)
        for i, r in enumerate(data.values()):
            r["order"] = i
        for case in CASES:
            for policy in POLICIES:
                result, matrix, groups = collect_one(dest, case, s, policy, lock, data, version, embeddings)
                loaded[case, policy, s] = result
                arrays[case][policy, s] = matrix
                for (key, group), counts in sorted(groups.items()):
                    by_group.append(dict(case=case, policy=policy, stream=s, dimension=key, group=group, **counts))
            print("Verified", case, s, len(POLICIES), "runs", flush=True)
    for case in CASES:
        for p in POLICIES:
            runs = [loaded[case, p, s] for s in TEST_STREAMS]
            mats = [arrays[case][p, s] for s in TEST_STREAMS]
            summaries.extend(summarize(case, p, [r], x) for r, x in zip(runs, mats))
            combined = summarize(case, p, runs, np.vstack(mats))
            pooled[case, p] = combined
            summaries.append(combined)
        intervals_all.extend(intervals(case, arrays[case]))
    report = dict(status="PASS", runs=len(loaded), historical_reference_runs=21,
                  requests=sum(r["n_requests"] for r in loaded.values()),
                  hits=sum(r["counts"]["exact"] + r["counts"]["semantic"] for r in loaded.values()),
                  mismatches=sum(r["counts"]["mismatch"] for r in loaded.values()),
                  unsafe=sum(r["unsafe"] for r in loaded.values()), stale=sum(r["stale"] for r in loaded.values()),
                  known_stale=0, capacities={k:b["budget_bytes"] for k,b in lock["budgets"].items()},
                  bootstrap=dict(seed=42, samples=10000, block_lengths=[50,500,1500], interval=.95))
    return report, dict(summary=summaries, groups=by_group, intervals=intervals_all,
                        comparisons=comparisons(pooled, history))


def manifest(dest):
    paths = [p for p in dest.rglob("*") if p.is_file() and p.suffix in (".json", ".csv", ".gz")]
    return "".join(f"{digest(p)}  {p.relative_to(dest).as_posix()}\n" for p in sorted(paths))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument("--export", action="store_true", help="Only write to a batch without audit files")
    args = parser.parse_args()
    report, tables = audit(args.out)
    if args.export:
        for label, rows in tables.items():
            write_rows(args.out / f"{label}.csv", rows)
        write_json(args.out / "audit.json", report)
        with (args.out / "SHA256SUMS").open("x", encoding="utf8", newline="\n") as f:
            f.write(manifest(args.out))
    for label, rows in tables.items():
        require(table(args.out / f"{label}.csv") == [{k:str(v) for k,v in r.items()} for r in rows], label)
    require(read(args.out / "audit.json") == report, "Report changed")
    require((args.out / "SHA256SUMS").read_text(encoding="utf8") == manifest(args.out), "Batch digest")
    print(report)
