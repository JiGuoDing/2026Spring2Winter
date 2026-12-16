"""Small paired integration checks only. No model calls or formal experiment outputs."""
import argparse
import json
import math
import statistics
import time
from pathlib import Path

import exp3_engine as eng
from run_exp3_multiscene import _load_dataset, _make_executor


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def same(a, b, what):
    require(eng._strip_non_deterministic_fields(a) == eng._strip_non_deterministic_fields(b), what)


def stats(values):
    return {"n": len(values), "median_ms": round(statistics.median(values), 3),
            "p95_ms": round(sorted(values)[math.ceil(len(values) * .95) - 1], 3)}


def check(out):
    out.mkdir(parents=True, exist_ok=False)
    contract, docs, changes, events = _load_dataset()
    local = _make_executor(contract, docs, changes, True, False, out)
    require(local.retriever.use_onnx, "Local ONNX model missing")
    remote = _make_executor(contract, docs, changes, True, True, out)
    api = remote.retriever
    report = {"health": api.status, "cases": [], "warm_probes": {}}
    try:
        for _ in range(12):
            require(api.request("health") == api.status, "service status changed")
        report["warm_health"] = stats([c["client_ms"] for c in api.calls[-12:]])
        ov = events["E01"]["online_visible"]
        catalog = ov["base_version_catalog"]
        same(local._build_public_table_schema(catalog), remote._build_public_table_schema(catalog), "schema")
        for eid in ("E01", "E02"):
            v = events[eid]["online_visible"]
            # Seed both caches from the same version; the engine then applies the event.
            ref = local.run_event(online_visible=v, arm="DARP", mode="controlled")
            start = len(api.calls)
            test = remote.run_event(online_visible=v, arm="DARP", mode="controlled")
            for field in ("rag_results", "sql_results", "active_branches"):
                same(ref[field], test[field], eid + " " + field)
            row = {"event": eid, "local_wall_ms": ref["total_wall_ms"],
                   "remote_wall_ms": test["total_wall_ms"]}
            for tool in ("rag", "sql"):
                log = test["log"]
                calls = [a for a in api.calls[start:] if a["tool"] == tool]
                warm = len(v[tool + "_steps"])
                hits = log[tool + "_reused"]
                same(hits, ref["log"][tool + "_reused"], "cache hit mismatch")
                actual = len(log[tool + "_executed"])
                require(len(calls) == warm + actual, "extra remote calls on cache hit")
                row[tool] = {"warmup": warm, "executed": actual, "hits": hits}
            report["cases"].append(row)
        for tool in ("sql", "rag"):
            require(any(row[tool]["executed"] for row in report["cases"]), "missing refresh")
            require(any(row[tool]["hits"] for row in report["cases"]), "missing cache hit")
        # Fixed repeated warm requests, excluding tunnel setup and cached Agent calls.
        for tool in ("sql", "rag"):
            def invoke(obj):
                if tool == "sql":
                    return obj._execute_sql(eng.EXP_DIR / ov["base_db"], ov["sql_steps"][0]["sql"], ov["permission"])
                s = ov["rag_steps"][0]
                return obj.retriever.retrieve(docs_store=docs, query_text=s["query_text"], rag_filters=s["rag_filters"])
            local_ms, remote_ms, service_ms = [], [], []
            for i in range(12):
                results = []
                for obj, metrics in ((local, local_ms), (remote, remote_ms)):
                    t = time.perf_counter()
                    results.append(invoke(obj))
                    metrics.append((time.perf_counter() - t) * 1000)
                service_ms.append(api.calls[-1]["service_ms"])
                same(*results, tool + " result mismatch")
                require(results[0].get("rows" if tool == "sql" else "items"), "empty sample")
            report["warm_probes"][tool] = {"local": stats(local_ms), "remote": stats(remote_ms),
                                            "service": stats(service_ms)}
        rejected = remote._execute_sql(eng.EXP_DIR / ov["base_db"], "PRAGMA user_version", ov["permission"])
        require(rejected["error"], "forbidden statement was accepted")
        report["forbidden_pragma_rejected"] = True
        report["request_count"] = len(api.calls)
        # Match the exact requests in the private service log, not just HTTP successes.
        from gpu04_client import REMOTE, read_service_log
        seen = {a["id"]: a for a in read_service_log(REMOTE, 500)}
        matched = [seen[c["id"]] for c in api.calls if c["id"] in seen]
        require(len(matched) == len(api.calls) and all(
            (a["tool"], a["service_ms"]) == (b["tool"], b["service_ms"])
            for a, b in zip(api.calls, matched)), "incomplete server trace")
        report["server_matched"] = len(matched)
        (out / "server.jsonl").write_text("".join(json.dumps(x) + "\n" for x in matched), encoding="utf-8")
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
    finally:
        api.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    check(parser.parse_args().out)
