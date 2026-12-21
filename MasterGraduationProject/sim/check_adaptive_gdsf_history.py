"""Confirm the unchanged historical mode, then pair old and new decisions at the same capacity."""
import csv
import gzip
import json
from collections import Counter

from .run_adaptive_gdsf import (DEFAULT, FORMAL, HISTORY, TEST_STREAMS, V12_DIR,
                                DatasetBundle, read, run_v5_byte_simulation)
from .audit_safe_reuse import require

FULL = "unified_gdsf_avoided"


def verify(dest=DEFAULT):
    bundle = DatasetBundle(V12_DIR)
    budget = read(FORMAL / "v5_budget_lock.json")
    for stream in TEST_STREAMS:
        observed = {}
        result = run_v5_byte_simulation(
            bundle, stream_name=stream, policy=FULL, budget_lock=budget,
            seed=42, observations=observed, enable_shadow_audit=False)
        stem = f"{stream}_{FULL}"
        ref = read(HISTORY / (stem + ".json"))
        checked = ("calls", "fg_mean_ms", "peak_total_bytes", "peak_pool_bytes", "final_pool_bytes",
                   "known_stale_hit_rate_pct", "silent_stale_hit_rate_pct", "accuracy_pct", "token_saving_pct")
        require(all(result[k] == ref[k] for k in checked), stream)
        with gzip.open(HISTORY / (stem + ".csv.gz"), "rt", encoding="utf-8") as f:
            old = list(csv.DictReader(f))
        with gzip.open(dest / "original_bytes" / (stem + ".csv.gz"), "rt", encoding="utf-8") as f:
            new = list(csv.DictReader(f))
        require(len(old) == len(new) == 15000, stream)
        changes = Counter()
        for i, (a, b, request) in enumerate(zip(old, new, bundle.get_stream(stream))):
            require(request["req_id"] == b["req_id"] and int(a["stream_index"]) == i, (stream, i))
            expected = (float(a["fg_ms"]), a["response"], int(a["correct"]), int(a["unsafe"]))
            require(observed[b["req_id"]] == expected, (stream, i, "old path changed"))
            before = "unsafe" if int(a["unsafe"]) else ("miss" if a["response"] == "miss" else "safe")
            after = "unsafe" if int(b["unsafe"]) else ("miss" if b["kind"] == "miss" else "safe")
            changes[before + "_to_" + after] += 1
        print(json.dumps(dict(stream=stream, checked=len(old), transitions=changes)), flush=True)


if __name__ == "__main__":
    verify()
