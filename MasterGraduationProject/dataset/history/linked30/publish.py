"""Merge the original line bytes and new measured work on the original clock."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
from hashlib import sha256
from heapq import merge
from pathlib import Path
import gzip
import io
import json
import msvcrt
import time

from linked30 import plan
from linked30.plan import HISTORY, ROOT, BASE, PRIVATE, PIN, build, digest, read, pin, load_lines, require
from track.release import audit_stats, count, newpairs

NAMES = ("requests.jsonl.gz","bindings.jsonl.gz","trace.jsonl.gz")
DOMAINS = ("wiki","filings")
DIAGNOSTICS = {"sql_ms", "elapsed_with_reference_ms"}


def log(*args):
    print(datetime.now(timezone.utc).isoformat(), *args, flush=True)


def original():
    with ExitStack() as files:
        streams = [files.enter_context(gzip.open(BASE/k)) for k in NAMES]
        for raw in zip(*streams,strict=True):
            q,b,t = map(json.loads,raw)
            require(q["id"]==b["id"]==t["id"] and q["at"]==t["at"],"source row alignment")
            yield (q["at"],q["id"]), (q|b,t,raw,"previous")


def generated(domain, receipt):
    folder = PRIVATE/domain
    source = receipt["source"]
    require(source == read(folder/"inputs.json") and source["domain"]==domain and
            source["plan"]==digest(PRIVATE/"plan.json"), "execution inputs")
    rows = [r for r in load_lines(PRIVATE/"scheduled.jsonl.gz") if r["scope"]==domain]
    cursor = 0
    for part in receipt["blocks"]:
        name = folder / "blocks" / f"{cursor:05}"
        path = name.with_suffix(".jsonl.gz")
        require(part["offset"]==cursor and read(name.with_suffix(".json"))==part and
                digest(path)==part["sha256"], "block drift")
        stop = cursor + part["count"]
        for r,t in zip(rows[cursor:stop],load_lines(path),strict=True):
            require((r["at"],r["id"])==(t["at"],t["id"]) and
                    r["source_request"]==t["derived"]["source_request"],"wrong receipt")
            yield r,t
        cursor = stop
    require(cursor==receipt["requests"]==len(rows), "truncated worker output")


def stripped(t):
    return dict(t,steps=[{k:v for k,v in s.items() if k not in DIAGNOSTICS} for s in t["steps"]])


def archive(sources, old):
    counters = {k:audit_stats() for k in ("previous","linked","combined")}
    users = defaultdict(set)
    states = defaultdict(Counter)
    seen = set()
    previous = None
    lineage, business = sha256(), sha256()
    memory = [io.BytesIO() for _ in NAMES]
    with ExitStack() as opened:
        streams = [opened.enter_context(gzip.GzipFile(fileobj=f,mode="wb",compresslevel=2,mtime=0)) for f in memory]
        for slot,(r,t,raw,origin) in merge(*sources,key=lambda row:row[0]):
            require((previous is None or previous < slot) and r["id"] not in seen and
                    (t["at"],t["id"])==slot and r["at"].startswith("2025-02-"), "order or ID")
            if origin=="linked":
                require(r["source_request"] in seen and r["parent"] is None and
                        r["action"]=="linked_review" and "case_source" not in r,"broken assignment")
                states[r["intent"]][t["derived"]["follow_up"]]+=1
            for kind in ("combined",origin):
                count(counters[kind],r,t)
                users[kind].add(r["user"])
            seen.add(r["id"])
            previous = slot
            lineage.update(raw[0])
            lineage.update(raw[1])
            business.update(build.encode(stripped(t)))
            for target,line in zip(streams,raw,strict=True):
                require(line.endswith(b"\n"),"truncated input")
                target.write(line)
    for kind,stats in counters.items():
        stats.update(users=len(users[kind]),distinct_sql=len(stats["by_tool"]))
    require(counters["previous"]==old["counts"]["combined"] and users["linked"]<=users["previous"],
            "prior observations changed")
    for f,name in zip(memory,NAMES,strict=True):
        pin(ROOT/name, f.getvalue())
        f.close()
    return dict(counts=counters,linked_outcomes=states,lineage_sha256=lineage.hexdigest(),
                business_sha256=business.hexdigest())


def assemble():
    old = plan.base()
    stage = read(PRIVATE/"plan.json")
    require(stage["program"]==digest(Path(plan.__file__)) and stage["old"]==PIN and
            all(digest(PRIVATE/name)==h for name,h in stage["hashes"].items()), "schedule drift")
    req,cases = plan.plan(plan.original(),plan.assignments())
    require(req==load_lines(PRIVATE/"scheduled.jsonl.gz") and cases==load_lines(PRIVATE/"cases.jsonl.gz"),
            "trigger replay failed")
    receipts = {d:read(PRIVATE/d/"summary.json") for d in DOMAINS}
    code = {}
    for record in receipts.values():
        for key,sha in record["source"]["code"].items():
            require(code.setdefault(key,sha)==sha==digest(HISTORY/key), "worker code changed")
    for path in ("linked30/publish.py","linked30/audit.py","track/build.py","track/release.py",
                 "expanded/wiki.py","expanded/sec.py","live/daily.py","live/finance.py","stability29.py",
                 "stability29_steps.py"):
        code[path] = digest(HISTORY/path)
    inputs = {"results/grow29/summary.json":PIN,"results/expanded_feb_v2/users.json":plan.DESK_SHA}
    for path in ("results/filing_business_v1.json","results/continuity_pages/report.json",
                 "results/affinity_pages/report.json","business/catalog/catalog.json"):
        inputs[path] = digest(HISTORY/path)
    for directory in ("affinity","continuity"):
        for f in (HISTORY/directory/"sql").glob("*.sql"):
            inputs[f.relative_to(HISTORY).as_posix()] = digest(f)
    ROOT.mkdir(parents=True,exist_ok=True)
    log("merging",len(req))
    sources = [original()] + [newpairs(generated(d,receipts[d]),"linked") for d in DOMAINS]
    summary = archive(sources, old)
    require(summary["counts"]["linked"]["requests"]==stage["requests"] and
            summary["counts"]["linked"]["sql_calls"]==sum(v["sql_calls"] for v in receipts.values()),
            "execution totals")
    names = list(old["files"])
    for name in names:
        if name not in NAMES:
            pin(ROOT/name,(BASE/name).read_bytes())
    extras = {"linked_cases.jsonl.gz":(PRIVATE/"cases.jsonl.gz").read_bytes(),
              "linked_policy.json":build.encode(plan.SETTINGS),
              "linked_execution.json":build.encode(dict(schedule=stage,receipts=receipts))}
    for name,blob in extras.items():
        pin(ROOT/name,blob)
    files = {name:digest(ROOT/name) for name in [*names,*extras]}
    summary.update(version="linked30",previous_version="grow29",previous_sha256=PIN,waves=old["waves"],
                   files=files,code=code,inputs=inputs,linked_decisions=stage["decisions"],
                   prior="All 101716 prior lines kept with their original timings and hosts. Prior levels are unchanged.",
                   constructed="User duties, attention rules, one hour delivery convention and next UTC 08 inbox are constructed.",
                   execution="Local, single-thread SQL per domain for added questions. No application result cache.",
                   sampled=False,cache_measured=False,model_execution=False)
    pin(ROOT/"summary.json",build.encode(summary))


def run():
    end = time.monotonic()+10800
    for domain in DOMAINS:
        marker = PRIVATE/domain/"summary.json"
        while not marker.is_file() or not marker.stat().st_size:
            if time.monotonic()>end:
                raise TimeoutError(domain)
            time.sleep(4)
    if not (ROOT/"summary.json").exists():
        assemble()
    from linked30.audit import audit
    log("reading all merged records and checking evidence")
    verified = audit(ROOT)
    pin(PRIVATE/"verified.json",build.encode(verified))
    log("verified",verified["requests"],verified["summary_sha256"])


if __name__=="__main__":
    with (PRIVATE/"publish.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        run()
