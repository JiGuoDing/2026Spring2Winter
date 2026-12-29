"""Read-only endpoint regression. Run from dataset/history using
python -B -m expanded.wiki_audit. Output is an audit, never a workload.
"""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path

from expanded.wiki import Backend, DEFAULT_ROOT, ENTRIES, duckdb, profile

ROOT = Path(os.getenv("UNIFIED_WIKI_ROOT", DEFAULT_ROOT))
T0 = "2025-02-01T00:00:00Z"
T1 = "2025-02-28T23:59:59Z"


def example(tool, variant):
    examples = ENTRIES[tool]["examples"]
    args = examples[variant % len(examples)].copy()
    if "start" in args:
        for key in ("start", "split", "stop"):
            args.pop(key, None)
        args["width_days"] = (7, 3)[variant]
    return args


def audit():
    counts = Counter()
    tools = {}
    digest = sha256()
    db = Backend(ROOT)
    try:
        for tool, entry in ENTRIES.items():
            variants = [example(tool, index) for index in range(len(entry["examples"]))]
            # Some scripts have no parameters. Recheck the second endpoint,
            # never duplicate an identical call to meet a target sample size.
            variants = [p for i, p in enumerate(variants) if p not in variants[:i]]
            details = dict(profile=profile(tool), variants=variants, calls=0, empty=0, changed_pairs=0)
            for scope in sorted(db.groups):
                for params in variants:
                    hashes = []
                    for at in (T0, T1):
                        record = db.execute(tool, params, at, "beta", scope)
                        if not record["verified"] or record["status"] not in ("ok", "empty"):
                            raise ValueError((tool, params, scope, at, record["status"]))
                        counts[record["status"]] += 1
                        details["calls"] += 1
                        details["empty"] += record["status"] == "empty"
                        hashes.append(record["reference_sha256"])
                        line = [tool, scope, record["scope_sha256"], params, at, record["as_of"],
                                record["bindings"], record["columns"], hashes[-1]]
                        digest.update((json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n").encode())
                    if hashes[0] != hashes[1]:
                        if details["profile"] == "opening":
                            raise ValueError(("Opening result changed", tool, params, scope))
                        details["changed_pairs"] += 1
            tools[tool] = details
        return dict(duckdb=duckdb.__version__, requests_generated=False, tenant="beta",
                    endpoints=[T0, T1], verified=sum(counts.values()), counts=counts,
                    scope_sizes={k: len(ids) for k, ids in db.groups.items()},
                    changed_tools=sorted(k for k, v in tools.items() if v["changed_pairs"]),
                    all_empty=sorted(k for k, v in tools.items() if v["empty"] == v["calls"]),
                    ordered_audit_sha256=digest.hexdigest(), source_hashes=db.source_hashes,
                    sql_hashes=db.sql_hashes, tools=tools)
    finally:
        db.close()


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
