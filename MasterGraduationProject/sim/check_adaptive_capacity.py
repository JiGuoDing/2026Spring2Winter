"""Cross-check unbounded peaks from resident payloads, and recompute tool mix offline."""
import csv
import gzip
import json
from collections import Counter
from unittest.mock import patch

from .audit_safe_reuse import require
from .run_adaptive_gdsf import (CASES, DEFAULT, EXP1, POLICIES, TEST_STREAMS, VAL, V12_DIR,
                               DatasetBundle, gate, read, run_v5_byte_simulation)
from .unified_byte_scheduler import UnifiedByteCache, estimate_chunk_bytes


def peaks(bundle, name, policy):
    # Check every new high-water mark against the set of actual residents.
    largest = Counter()
    total = 0
    raw = UnifiedByteCache._add_item_raw

    def measured(cache, item):
        nonlocal total, largest
        raw(cache, item)
        if cache.total_bytes <= total and all(v <= largest[k] for k, v in cache.pool_bytes.items()):
            return
        bytes_by_type = Counter()
        chunks = set()
        for resident in cache.items.values():
            bytes_by_type[resident.obj_type] += resident.size_bytes
            chunks.update(resident.rag_chunks)
        bytes_by_type["rag"] += sum(map(estimate_chunk_bytes, chunks))
        require(bytes_by_type == Counter(cache.pool_bytes), (name, "resident bytes"))
        require(sum(bytes_by_type.values()) == cache.total_bytes, (name, "total bytes"))
        largest |= bytes_by_type
        total = max(total, sum(bytes_by_type.values()))

    cap = 10**9
    lock = dict(budget_bytes=cap, fixed_pool_quotas_bytes=dict.fromkeys(("resp","plan","act","rag"), cap))
    trace = []
    with patch.object(UnifiedByteCache, "_add_item_raw", measured):
        result = run_v5_byte_simulation(bundle, stream_name=VAL, policy="unified_lru_v5",
                    budget_lock=lock, reuse_policy=policy, outcomes=trace)
    previous = read(DEFAULT / f"validation_{name}.json")
    require(total == previous["peak_live_total_bytes"] and largest == previous["peak_live_pool_bytes"], name)
    require(result["scheduler_mgmt"]["eviction_steps"] == 0, name)
    by_id = {row[0]: list(map(str, row)) for row in trace}
    with gzip.open(DEFAULT / f"validation_{name}.csv.gz", "rt", encoding="utf8") as f:
        rows = list(csv.reader(f))[1:]
    require(len(rows) == len(by_id) == 15000 and all(by_id[r[0]] == r for r in rows), name)
    return dict(peak=total, by_type=largest, checked=len(rows), evictions=0)


def tools(bundle):
    result = []
    for s in TEST_STREAMS:
        levels = {r["req_id"]: bundle.task_difficulty(r) for r in bundle.get_stream(s)}
        for case in CASES:
            for p in POLICIES:
                counts, duration = Counter(), Counter()
                stem = DEFAULT / case / (s + "_" + p)
                with gzip.open(stem.with_suffix(".csv.gz"), "rt", encoding="utf8") as f:
                    for r in csv.DictReader(f):
                        if int(r["act"]):
                            label = levels[r["req_id"]]
                            counts[label] += 1
                            duration[label] += float(r["act_ms"])
                require(sum(counts.values()) == read(stem.with_suffix(".json"))["calls"]["act_calls"], stem)
                result.append(dict(stream=s, case=case, strategy=p, calls=counts, elapsed_ms=duration))
    return result


if __name__ == "__main__":
    bundle = DatasetBundle(V12_DIR)
    print(json.dumps(dict(legacy=peaks(bundle, "legacy", None),
                          adaptive=peaks(bundle, "adaptive", gate(read(EXP1 / "lock.json"))),
                          tool_mix=tools(bundle)), indent=2))
