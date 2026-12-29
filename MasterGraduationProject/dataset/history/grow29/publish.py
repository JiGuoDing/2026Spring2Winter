"""Publish one chronological stream only at the first full-cohort crossing."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, timezone
import gzip
import json
import msvcrt

from grow29 import audit
from grow29.cohorts import BASE, PRIVATE, ROOT, PIN, TARGET, base, g, digest, require, save
from grow29.reviews import wait_for
from track import build, release
from unified.generate import load_lines, pin


def log(*args):
    print(datetime.now(timezone.utc).isoformat(), *args, flush=True)


def unchanged():
    """Retain the uncompressed raw bytes, including every original execution timestamp."""
    with ExitStack() as handles:
        streams = [handles.enter_context(gzip.open(BASE / name, "rb")) for name in release.names]
        for raw in zip(*streams, strict=True):
            q, b, trace = map(json.loads, raw)
            require(q["id"] == b["id"] == trace["id"] and q["at"] == trace["at"], "base alignment")
            r = q | b
            # Only cohorts 11 and 12 had regular SQL served by the local backend in the parent.
            origin = ("tracking" if "case_source" in r else
                      "new_users" if trace["steps"][0]["host"] == "local" else "inherited")
            yield (q["at"], q["id"]), (r, trace, raw, origin)


def stream(folder, requests, trace):
    with gzip.open(folder / requests, "rb") as a, gzip.open(folder / trace, "rb") as b:
        for row, result in zip(a, b, strict=True):
            r, t = json.loads(row), json.loads(result)
            require((r["id"], r["at"]) == (t["id"], t["at"]), "staged trace mismatch")
            yield r, t


def step(levels, entry, info):
    old = levels[-1]
    n = info["wave"]
    require(old["requests"] < TARGET and old["wave"]+1 == n == entry["wave"] and
            info["users"] == entry["users"] == 60 and info["count"] == entry["regular"] and
            0 <= info["reviews"] <= entry["max_follow_ups"], "extra or truncated cohort")
    current = dict(wave=n, users=old["users"]+60, requests=old["requests"]+info["count"]+info["reviews"],
                   regular=info["count"], reviews=info["reviews"])
    require(entry["low"] <= current["requests"] <= entry["high"], "invalid size")
    levels.append(current)


def assemble(entries, proofs, parent):
    sources = [unchanged()]
    levels = [dict(wave=12, users=900, requests=58630)]
    cases = load_lines(BASE/"cases.jsonl.gz")
    users = g.data(BASE/"users.json")
    waves = g.data(BASE/"waves.json")
    for entry, info in zip(entries, proofs, strict=True):
        step(levels, entry, info)
        folder = PRIVATE / str(entry["wave"])
        for filename, key in (("group.json", "group"), ("rows.jsonl.gz", "rows"),
                              ("trace.jsonl.gz", "trace"), ("reviews.jsonl.gz", "reviews"),
                              ("review_trace.jsonl.gz", "review_trace"), ("cases.jsonl.gz", "cases")):
            require(digest(folder / filename) == info[key+"_sha256"], "wave changed: " + filename)
        require(info["environment_sha256"] == digest(g.OUT/"dual/environment.json"), "host or SQL drift")
        users["additional"].append(g.data(folder/"group.json"))
        waves.append(info)
        cases.extend(load_lines(folder/"cases.jsonl.gz"))
        sources.append(release.newpairs(stream(folder,"rows.jsonl.gz","trace.jsonl.gz"), "new_users"))
        sources.append(release.newpairs(stream(folder,"reviews.jsonl.gz","review_trace.jsonl.gz"), "tracking"))
    require(levels[-1]["requests"] >= TARGET, "threshold not reached")
    ROOT.mkdir(exist_ok=True)
    record = release.archive_stream(ROOT, sources, True)
    require(record["old_uncompressed_sha256"] == parent["old_uncompressed_sha256"], "base changed")
    require(record["counts"]["combined"]["requests"] == levels[-1]["requests"], "request totals")
    cases.sort(key=lambda c: (c["source_at"], c["source"]))
    counts = defaultdict(Counter)
    for c in cases:
        counts[c["scope"]][c["state"]] += 1
    contents = {
        "cases.jsonl.gz": gzip.compress(b"".join(map(build.encode,cases)),compresslevel=4,mtime=0),
        "users.json": build.encode(users), "policy.json": (BASE/"policy.json").read_bytes(),
        "waves.json": build.encode(waves), "levels.json": build.encode(levels),
        "environment.json": (PRIVATE/"environment.json").read_bytes(),
        "queue.json": (PRIVATE/"queue.json").read_bytes(),
    }
    for k, blob in contents.items():
        pin(ROOT/k, blob)
    code = parent["code"].copy()
    for module, stamp in (g.data(PRIVATE/"execution.json")["code"] | g.data(PRIVATE/"review_inputs.json")).items():
        require(code.setdefault(module, stamp) == stamp, "changed toolchain")
    for name in ("grow29/audit.py", "grow29/publish.py"):
        code[name] = digest(g.HISTORY/name)
    files = {k:digest(ROOT/k) for k in [*release.names, *contents]}
    record.update(version=ROOT.name, previous_version=BASE.name, previous_sha256=PIN, target=TARGET,
                  waves=[r["wave"] for r in waves], cases=counts, files=files, inputs=parent["inputs"], code=code,
                  verified_original_lines=True, policy=parent["constructed"], constructed=parent["constructed"],
                  prior="58,630 earlier request, binding and receipt lines retained. No re-execution of old SQL.",
                  execution="New regular calls used the original signed gpu04/gpu05 CPU backends. New reviews ran locally.",
                  stop="Consecutive complete cohorts. Stop on the first cumulative count >= 100000, including reviews.",
                  cache_measured=False, sampled=False, model_execution=False)
    pin(ROOT/"summary.json", build.encode(record))
    return record


def run():
    parent = base()
    queue = g.data(PRIVATE/"queue.json")
    require(queue["parent"] == PIN and queue["target"] == TARGET, "parent drift")
    levels = [dict(wave=12, users=900, requests=58630)]
    proofs = []
    for entry in queue["entries"]:
        proof = wait_for(PRIVATE/str(entry["wave"])/"summary.json")
        step(levels, entry, proof)
        proofs.append(proof)
        log("checked batch", levels[-1])
    require(levels[-1]["requests"] >= TARGET, "not complete")
    if not (ROOT/"summary.json").exists():
        log("merging")
        assemble(queue["entries"], proofs, parent)
    log("checking previous bytes, complete cohorts and chronological triggers")
    mark = audit.audit(ROOT)
    pin(PRIVATE/"verified.json", build.encode(mark))
    log("complete", mark)


if __name__ == "__main__":
    with (PRIVATE/"publication.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        run()
