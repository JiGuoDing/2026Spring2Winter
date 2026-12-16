"""Check recorded service requests, SQLite truth coverage, and the benchmark summary."""
import argparse
from collections import Counter
import json
import statistics
from pathlib import Path

from gpu04_client import REMOTE, SCALE, read_service_log
from bench_gpu04_tools import stats


def read(file):
    return [json.loads(l) for l in file.read_text(encoding="utf-8").splitlines() if l]


def ensure(condition, msg):
    if not condition:
        raise ValueError(msg)


def audit(root):
    verified = read(root/"verified/checks.jsonl")
    load = read(root/"load/samples.jsonl")
    summary = json.loads((root/"load/summary.json").read_text(encoding="utf-8"))
    ensure(len(verified)==18 and {r["event"] for r in verified}=={f"E{i:02d}" for i in range(1,19)}, "events")
    ensure(not any(r["errors"] for r in verified), "contract mismatch")
    ensure(not summary["conflicts"], "unstable tool output")
    report = {"events":len(verified), "trace":{}, "totals":{}}
    for tool in ("sql","rag"):
        report["totals"][tool] = {k:sum(x[tool][k] for x in verified) for k in ("full","executed","warm","hits")}
    report["sql_checks"] = {k:sum(x["sql_checks"][k] for x in verified) for k in ("v0","target")}
    report["evidence_steps"] = sum(x["evidence_steps"] for x in verified)
    # Sequential trace order is full, cache warmup, post-update calls, SQL checks.
    # Exclude warmup and offline checks from the post-update comparison.
    trace = read(root/"verified/gpu04_scale_calls.jsonl")
    ensure(trace[0]["tool"]=="health","expected health check")
    pos = 1
    by_event = []
    for case in verified:
        row = {"event": case["event"]}
        for phase in ("full","warm","executed","validation"):
            counts = ({"sql":sum(case["sql_checks"].values()),"rag":0} if phase=="validation"
                      else {kind:case[kind][phase] for kind in ("sql","rag")})
            end = pos + sum(counts.values())
            batch = trace[pos:end]
            ensure(all(sum(r["tool"]==kind for r in batch)==count for kind,count in counts.items()),
                   "unexpected trace order")
            if phase!="validation":
                row[phase+"_ms"] = round(sum(r["client_ms"] for r in batch),4)
            pos = end
        by_event.append(row)
    ensure(pos==len(trace),"unmatched calls")
    diffs = [r["full_ms"]-r["executed_ms"] for r in by_event]
    report["tool_time_only"] = dict(events=by_event,paired_median_ms=statistics.median(diffs),
                                   positive=sum(d>0 for d in diffs),nonpositive=sum(d<=0 for d in diffs))
    measured = [r for r in load if r["phase"]=="measure"]
    report["measured"] = len(measured)
    ensure(not any("error" in r for r in load), "request errors")
    ensure(len(measured)==288, "unexpected sample count")
    for group in summary["results"]:
        rows = [r for r in load if all(r[k]==group[k] for k in ("backend","tool","phase","workers"))]
        ensure(len(rows)==group["n"], "sample mismatch")
        for field in ("client_ms","service_ms","rerank_ms","background","reranked"):
            if field in group:
                ensure(stats([r[field] for r in rows])==group[field],field)
    for mode,folder,trace in [("scale",SCALE,"gpu04_scale_calls.jsonl"),("light",REMOTE,"gpu04_calls.jsonl")]:
        calls = read(root/"verified"/trace)
        for f in sorted((root/"load"/mode).glob("*/"+trace)):
            calls.extend(read(f))
        ids = {r["id"] for r in calls}
        ensure(len(ids)==len(calls),"duplicate request ID")
        ensure(all(r["id"] in ids for r in load if r["backend"]==mode), "benchmark ID")
        source = root/"verified"/(mode+"_server.jsonl")
        if not source.exists():
            records = read_service_log(folder)
            matches = [x for x in records if x["id"] in ids]
            ensure(len(matches)==len(ids),"missing server records")
            source.write_text("".join(json.dumps(x)+"\n" for x in matches),encoding="utf-8")
        server = {r["id"]:r for r in read(source)}
        for r in calls:
            s = server[r["id"]]
            ensure((s["tool"],s["service_ms"])==(r["tool"],r["service_ms"]), "service mismatch")
        report["trace"][mode] = dict(Counter(r["tool"] for r in calls))
    print(json.dumps(report,indent=2))
    dest = root/"audit_with_timings.json"
    if dest.exists():
        ensure(json.loads(dest.read_text())==report,"stored audit mismatch")
    else:
        dest.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    audit(p.parse_args().root)
