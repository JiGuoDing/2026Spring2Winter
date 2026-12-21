"""Read-only by default. Check decisions against raw event histories without re-running the simulator."""
import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from .online_cluster import extract_online_query_slots
from .run_safe_reuse import ROOT, DEFAULT, V12_DIR, TEST_STREAMS, VAL, BASE, LEGACY, write_rows, write_json

PILOT = ROOT / "design/research/实验一_自适应安全复用里程碑_2026-12-21/pilot.csv"
PERMISSIONS = {"public": 1, "staff": 2, "restricted": 3}
slots = lru_cache(maxsize=3000)(extract_online_query_slots)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def timestamp(x):
    return int(datetime.fromisoformat(x.replace("Z", "+00:00")).timestamp())


def inputs(stream, cut):
    q = [json.loads(x) for x in (V12_DIR / f"streams/{stream}.jsonl").read_bytes().splitlines()]
    updates = [json.loads(x) for x in (V12_DIR / f"updates/{stream}_updates.jsonl").read_bytes().splitlines()]
    clock, docs, versions = defaultdict(list), defaultdict(list), defaultdict(list)
    for u in sorted(updates, key=lambda x: x["timestamp"]):
        t = timestamp(u["timestamp"])
        clock[u["domain"]].append(t)
        docs[u["doc_id"]].append(t)
        versions[u["doc_id"]].append((timestamp(u["eval_only"]["effective_at"]), u["new_ver"]))

    def version(d, t):
        return max([1] + [v for start, v in versions[d] if start <= t])

    data = {}
    for r in q:
        t = timestamp(r["timestamp"])
        if stream == VAL and t < cut:
            continue
        e = r["eval_only"]
        r["ts"] = t
        r["notices"] = bisect_right(clock[r["domain"]], t)
        r["versions"] = {d: version(d, t) for d in e["gold_doc_ids"]}
        observed = {k.split("#")[0] for k in r["observed_rag_chunks"]}
        require(observed and observed == set(r["observed_doc_ids"]), r["req_id"])
        r["invalid_at"] = min((x for d in observed for x in docs[d] if x > t), default=math.inf)
        data[r["req_id"]] = r
    require(len(data) == (7199 if stream == VAL else 15000), stream)
    return data, version


def check_trace(path, row, data, version, daily, embeddings):
    """Reconstruct correctness of reuse (separate from modeled answer accuracy)."""
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    trace = {r["req_id"]: r for r in records}
    require(len(trace) == len(records) and trace.keys() == data.keys(), path)
    stats, groups = Counter(), defaultdict(Counter)
    latencies, paired = [], []
    for i, r in data.items():
        item = trace[i]
        kind, sid = item["kind"], item["source"]
        hit = kind in ("exact", "semantic")
        bad = stale = mismatch = False
        if hit:
            src = data[sid]
            age = r["ts"] - src["ts"]
            require(trace[sid]["kind"] == "miss" and age >= 0 and sid != i, (path, i, "origin"))
            require(src["snapshot"]["index"] == r["snapshot"]["index"] and
                    PERMISSIONS[src["permission"]] <= PERMISSIONS[r["permission"]] and
                    src["domain"] == r["domain"] and r["ts"] < src["invalid_at"], (path, i, "validity"))
            if row["ttl_minutes"] is not None:
                require(age <= row["ttl_minutes"] * 60, (path, i, "TTL"))
            if row["budget"] is not None:
                exposure = (age * daily[r["domain"]] / 86400 + (r["notices"] - src["notices"])) / 2
                require(exposure <= row["budget"] + 1e-10, (path, i, "exposure"))
            if kind == "exact":
                require(src["query_text"] == r["query_text"] and src["permission"] == r["permission"],
                        (path, i, "key"))
            else:
                mismatch = src["eval_only"]["task_id"] != r["eval_only"]["task_id"]
                if row["c1_mode"] in ("lightweight_feedback_v5", "structure_only_v5", "route_y_c1"):
                    a, b = [slots(x["query_text"], x["domain"]) for x in (src, r)]
                    sim = float(embeddings[src["query_text"]] @ embeddings[r["query_text"]])
                    require(a.hard_param_key() == b.hard_param_key() and sim >= .92, (path, i, "guard"))
                    if row["subject"] and a.subject_terms and b.subject_terms:
                        require(a.subject_terms == b.subject_terms, (path, i, "subject"))
            stale = any(version(d, r["ts"]) != ver for d, ver in src["versions"].items())
            bad = mismatch or stale
        else:
            require(kind == "miss" and not sid, (path, i, "kind"))
        require(int(item["unsafe"]) == bad and int(item["stale"]) == stale, (path, i, "truth"))
        correct = int(item["accurate"])
        require(correct in (0, 1) and not (correct and bad), (path, i, "accuracy"))
        ms = float(item["fg_ms"])
        latencies.append(ms)
        safe = int(hit and not bad)
        paired.append((safe, int(bad)))
        stats[kind] += 1
        stats["accurate"] += correct
        stats["sem_tp"] += int(kind == "semantic" and not bad)
        stats["mismatch"] += int(mismatch)
        stats["stale"] += int(stale)
        for key, label in (("domain", r["domain"]), ("regime", r["eval_only"]["regime_tag"])):
            g = groups[key, label]
            g["requests"] += 1
            g["safe"] += safe
            g["unsafe"] += int(bad)
            g["stale"] += int(stale)
    values = np.asarray(paired, dtype=np.int32)
    n = len(data)
    expected = dict(safe=int(values[:, 0].sum()), unsafe_reuses=int(values[:, 1].sum()),
                    known_stale_hits=0, silent_stale_hits=stats["stale"], n_requests=n,
                    good_requests=stats["accurate"], resp_exact_hits=stats["exact"],
                    resp_sem_hits=stats["semantic"], resp_sem_tp=stats["sem_tp"],
                    accuracy_pct_exact=100 * stats["accurate"] / n,
                    fg_mean_ms_exact=statistics.fmean(latencies),
                    fg_p95_ms_exact=sorted(latencies)[round(.95 * (n-1))])
    for k, val in expected.items():
        require(abs(row[k]-val) < 1e-7, (path, k, row[k], val))
    return values, groups, stats["mismatch"]


def bootstrap(pairs):
    result = []
    for target, ref in (("adaptive", BASE), ("adaptive", "fixed60"), ("adaptive", "fixed120"),
                        ("adaptive_60_cap", "fixed60"), ("adaptive_120_cap", "fixed120"),
                        ("adaptive", "exposure_only"), ("adaptive", "subject_only")):
        diff = np.stack([pairs[s, target] - pairs[s, ref] for s in TEST_STREAMS])
        for length in (50, 500, 1500):
            k = 15000 // length
            rng = np.random.default_rng(42)
            scores = np.zeros((10000, 2))
            for stream in diff.reshape(3, k, length, 2).sum(axis=2):
                for j in range(0, 10000, 500):
                    scores[j:j+500] += stream[rng.integers(k, size=(500, k))].sum(axis=1)
            ci = np.quantile(scores / 450, [.025, .975], axis=0)
            for idx, name in enumerate(("safe", "unsafe")):
                result.append(dict(target=target, reference=ref, block=length, metric=name,
                                   delta_per100=float(diff[:, :, idx].sum()/450),
                                   low=float(ci[0, idx]), high=float(ci[1, idx])))
    return result

def check_reference(row, ref):
    for k, value in ref.items():
        if k in ("strategy", "stream", "c1_mode") or value is None:
            require(row[k] == value, (row["strategy"], k))
        else:
            require(abs(row[k] - float(value)) < 1e-6, (row["stream"], row["strategy"], k))


def audit(dest):
    lock = read(dest / "lock.json")
    for p, digest in lock["inputs"].items():
        require(hashlib.sha256((ROOT / p).read_bytes()).hexdigest() == digest, p)
    # The simulation clock measures seconds from the first validation day.
    cut = timestamp("2024-05-15T00:00:00Z") + lock["cut"]
    updates = (V12_DIR / f"updates/{VAL}_updates.jsonl").read_bytes().splitlines()
    daily = Counter(u["domain"] for u in map(json.loads, updates) if timestamp(u["timestamp"]) < cut)
    require(daily == lock["daily_counts"] and sum(daily.values()) == 112, daily)
    with np.load(V12_DIR / "query_embeddings_v1.npz", allow_pickle=False) as z:
        emb = dict(zip(z["query_texts"].tolist(), z["embeddings"].astype(np.float32)))
    old = read(ROOT / "sim/results/v5_ch1/summary_report.json")["exp1_unrounded_rows"]
    original = {(r["stream"], r["strategy"]): r for r in old}
    pilots = {(r["stream"], r["strategy"]): r for r in table(PILOT)}
    require(len(original) == len(pilots) == 18, "Missing references")
    for file in ("validation", "test"):
        flat = table(dest / (file + ".csv"))
        identities = {(e["stream"], e["strategy"]) for e in flat}
        require(len(identities) == len(flat) == (15 if file == "validation" else 45), file)
        require({s for s, _ in identities} == ({VAL} if file == "validation" else set(TEST_STREAMS)), file)
        for entry in flat:
            r = read(dest / "runs" / (entry["stream"] + "__" + entry["strategy"] + ".json"))["row"]
            require(entry == {k: "" if v is None else str(v) for k, v in r.items()}, entry)
    pairs, strata, verified, rows = {}, [], [], {}
    for stream in (VAL, *TEST_STREAMS):
        data, version = inputs(stream, cut)
        files = sorted((dest / "runs").glob(f"{stream}__*.json"))
        require(len(files) == 15, stream)
        for f in files:
            raw = read(f)
            row = raw["row"]
            a = row["strategy"]
            key = (stream, a)
            require(f.stem == f"{stream}__{a}" and row["stream"] == stream, f)
            policy = raw["policy"] or {}
            require(row["budget"] == policy.get("budget") and row["ttl_minutes"] == policy.get("ttl_minutes")
                    and row["subject"] == policy.get("subject", False), (key, "policy"))
            for k, value in raw["metrics"]["raw_counts"].items():
                observed = row["resp_sem_hits"] - row["resp_sem_tp"] if k == "resp_sem_fp" else row[k]
                require(observed == value, (key, k))
            if stream != VAL:
                require(raw["policy"] == lock["policies"][a], key)
                require(row["c1_mode"] == LEGACY.get(a, "lightweight_feedback_v5"), key)
            require(all(raw["config"][k] == v for k, v in lock["settings"].items()), key)
            if row["budget"] is not None:
                require(dict(raw["policy"]["daily_counts"]) == daily, key)
            if key in original:
                check_reference(row, original[key])
            if key in pilots:
                check_reference(row, pilots[key])
            measures, groups, mismatch = check_trace(
                f.with_suffix(".csv.gz"), row, data, version, daily, emb)
            verified.append(dict(stream=stream, strategy=a, requests=len(data),
                                 hits=row["safe"]+row["unsafe_reuses"], mismatches=mismatch,
                                 historical_match=key in original, pilot_match=key in pilots))
            rows[key] = row
            if stream != VAL:
                pairs[key] = measures
                for (group, label), g in sorted(groups.items()):
                    strata.append(dict(stream=stream, strategy=a, group=group, label=label, **g))
        print("Checked", stream, len(files), "runs", flush=True)
    require(original.keys() <= rows.keys() and pilots.keys() <= rows.keys(), "Missing runs")
    grid = [r for (s, _), r in rows.items() if s == VAL and r["budget"] is not None]
    require(sorted(r["budget"] for r in grid) == lock["grid"], "Grid")
    for a, ref in lock["references"].items():
        cap = rows[VAL, ref]["unsafe_reuses"]
        chosen = min((-r["safe"], r["unsafe_reuses"], r["budget"]) for r in grid
                     if r["unsafe_reuses"] <= cap)[2]
        require(lock["selected"][a] == chosen and all(rows[s, a]["budget"] == chosen
                for s in TEST_STREAMS), a)
    totals = []
    for a in lock["policies"]:
        group = [rows[s, a] for s in TEST_STREAMS]
        def total(k):
            return sum(r[k] for r in group)
        n = total("n_requests")
        totals.append(dict(strategy=a, requests=n, safe=total("safe"), unsafe=total("unsafe_reuses"),
                           stale=total("silent_stale_hits"), known_stale=total("known_stale_hits"),
                           safe_semantic=total("resp_sem_tp"), safe_per100=round(total("safe")*100/n, 4),
                           unsafe_per100=round(total("unsafe_reuses")*100/n, 4),
                           mean_ms=round(total("fg_mean_ms_exact")/len(group), 4),
                           mean_stream_p95_ms=round(total("fg_p95_ms_exact")/len(group), 4),
                           accuracy_pct=round(100*total("good_requests")/n, 4)))
    report = dict(status="PASS", validation_runs=15, test_runs=45, historical_rows=18, pilot_rows=18,
                  requests=sum(r["requests"] for r in verified), hits=sum(r["hits"] for r in verified),
                  test_requests=sum(t["requests"] for t in totals), selected=lock["selected"])
    return report, {"summary": totals, "intervals": bootstrap(pairs), "strata": strata, "checks": verified}


def manifest(dest):
    paths = list((dest / "runs").glob("*")) + list(dest.glob("*.json")) + list(dest.glob("*.csv"))
    return "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(dest).as_posix()}\n"
                   for p in sorted(paths))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT)
    parser.add_argument("--export", action="store_true", help="Create review files once")
    parser.add_argument("--seal", action="store_true", help="Add a missing manifest after verifying existing exports")
    args = parser.parse_args()
    report, tables = audit(args.out)
    if args.export:
        for name, rows in tables.items():
            write_rows(args.out / f"{name}.csv", rows)
        write_json(args.out / "audit.json", report)
    else:
        for name, rows in tables.items():
            require(table(args.out / f"{name}.csv") == [{k: str(v) for k, v in r.items()} for r in rows], name)
        require(read(args.out / "audit.json") == report, "audit.json")
    sums = args.out / "SHA256SUMS"
    if args.export or args.seal:
        with sums.open("x", encoding="utf-8", newline="\n") as f:
            f.write(manifest(args.out))
    require(sums.read_text(encoding="utf-8") == manifest(args.out), "Batch digest mismatch")
    print(report)
