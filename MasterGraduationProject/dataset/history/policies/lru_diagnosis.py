"""Attribute Wikimedia LRU differences on the signed February replay, without rerunning SQL.

python -B -m policies.lru_diagnosis [--seal]
Default: recompute and compare the sealed files. A positive saving is final minus joint.
"""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path

from cachebench.core import LIMIT, Pool, check, pack, payload, tool_args, view


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/policy_diagnosis"
BASE = "results/scale_feb_v5/"
INITIAL = "results/cache_feb_v5/"
REVERSED = "results/cache_order_feb_v5/"
EDIT = "rolling/edit_neighbors"
ARMS = ("final", "joint")


def digest(path):
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Inputs:
    """Follow existing two-host receipts locally, from the reversal back to no cache."""
    def __init__(self):
        self.hashes = {}
        self.index = {}
        for release in (REVERSED + "distribution.json", "results/continuity_distribution.json",
                        BASE + "distribution.json"):
            if self.index:
                self.checked(release)
            else:
                self.hashes[release] = digest(ROOT / release)
            data = json.loads((ROOT / release).read_bytes())
            key = sha256(pack(data["index"])).hexdigest()
            check([r["host"] for r in data["receipts"]] == ["gpu04", "gpu05"], "receipts")
            for r in data["receipts"]:
                files = data["index"]["files"][r["host"]]
                check(r["index_sha256"] == key and r["path"].endswith("/" + key) and
                      len(files) == r["files"] and sum(n for n, _ in files.values()) == r["bytes"],
                      "inconsistent local receipt")
                for name, stamp in files.items():
                    check(self.index.setdefault(name, stamp) == stamp, "conflicting receipt")
        self.checked("cachebench/core.py")
        self.a = self.read(INITIAL + "summary.json")
        self.b = self.read(REVERSED + "summary.json")
        self.paths = {Path(name).name: name for name in self.a["blocks"]}
        self.catalog = self.read("business/catalog/catalog.json")["entries"]
        self.branches = self.read(BASE + "policy.json")["branches"]
        self.trace = self.checked(BASE + "dual/trace.jsonl.gz")
        self.requests = self.checked(BASE + "requests.jsonl.gz")
        self.bindings = self.checked(BASE + "bindings.jsonl.gz")
        check(self.a["reference_sha256"] == self.hashes[BASE + "dual/trace.jsonl.gz"] ==
              self.read(BASE + "dual/summary.json")["trace_sha256"], "reference trace")
        check(self.b["build"]["build"] == self.a["build"], "runtime changed")

    def checked(self, name):
        path = ROOT / name
        h = digest(path)
        check(self.index[name] == [path.stat().st_size, h], "unsigned input " + name)
        self.hashes[name] = h
        return path

    def read(self, name):
        return json.loads(self.checked(name).read_bytes())

    def blocks(self, day):
        blocks = {}
        for arm in ARMS:
            name = f"gpu04_{day}_{arm}.json.gz"
            for i, (prefix, index, report) in enumerate(((INITIAL, self.paths[name], self.a),
                                                         (REVERSED, name, self.b)), 1):
                path = self.checked(prefix + index)
                check(self.hashes[prefix + index] == report["blocks"][index], "block changed")
                block = json.loads(gzip.decompress(path.read_bytes()))
                check((block["host"], block["arm"], block["day"], block["limit"], block["build"])
                      == ("gpu04", arm, day, LIMIT, report["build"]), "different run")
                blocks[arm, i] = block
        check(len({b["input_sha256"] for b in blocks.values()}) == 1, "plan mismatch")
        return blocks

    def rows(self):
        last = ("", "")
        with gzip.open(self.requests) as public, gzip.open(self.bindings) as bound, gzip.open(self.trace) as trace:
            for raw in zip(public, bound, trace, strict=True):
                r, b, t = map(json.loads, raw)
                check(r["id"] == b["id"] == t["id"] and r["at"] == t["at"] and
                      last < (r["at"], r["id"]), "timeline")
                last = r["at"], r["id"]
                if b["scope"] != "wiki":
                    continue
                r.update(b)
                plan = {k: r[k] for k in ("id", "at", "tenant", "scope", "object", "mode",
                                          "intent", "params", "steps")}
                plan["chain"] = r["intent"] in self.branches
                args = []
                for name in r["steps"][:1] if plan["chain"] else r["steps"]:
                    slots = self.catalog[name]["inputs"]
                    keys = slots.keys() - {"clock", "tenant", "start", "stop", "split"}
                    if "start" in slots:
                        keys.add("width_days")
                    args.append({k: r["params"][k] for k in keys})
                yield dict(plan, args=args), t


class TracedPool(Pool):
    """Remember the insertion that last displaced a whole answer from this arm."""
    def __init__(self, limit=LIMIT):
        super().__init__(limit)
        self.displaced = {}
        self.writes = Counter()

    def put(self, k, blob, src, arrival):
        kind, _, name, *_ = json.loads(k)
        self.insertion = dict(kind=kind, name=name, id=src, bytes=len(k) + len(blob))
        super().put(k, blob, src, arrival)
        if k in self.data:
            self.displaced.pop(k, None)
            self.writes[kind] += len(k) + len(blob)

    def drop(self, k, cause):
        if cause == "evicted" and k.startswith(b'["answer",'):
            blob, src = self.data[k]
            self.displaced[k] = dict(previous=src, answer_bytes=len(k) + len(blob),
                                     triggering_insert=self.insertion)
        super().drop(k, cause)


def component(f, j):
    return "common" if f and j else "saved" if f else "added" if j else "neither"


def measure(step, ns, size):
    """One row per no-cache request/step. Reference SQL is never imputed."""
    part = component(bool(ns["final"]), bool(ns["joint"]))
    c = Counter(steps=1)
    c[part] += 1
    sql = step["sql_ms"]
    fixed = None if sql is None else round(sql * 1e6)
    for arm, pair in ns.items():
        if not pair:
            continue
        c[arm] += 1
        c[arm + "_tool_bytes"] += size
        for i, value in enumerate(pair, 1):
            c[f"{arm}_{i}_ns"] += value
            c[f"{part}_{arm}_{i}_ns"] += value
        if fixed is None:
            c[arm + "_untimed"] += 1
            c[arm + "_untimed_backend_sum_ns"] += sum(pair)
        else:
            c[arm + "_ref_sql_ns"] += fixed
    if fixed is None:
        c[part + "_untimed"] += 1
        if part in ("saved", "added"):
            c[part + "_untimed_backend_sum_ns"] += sum(ns["final"] + ns["joint"])
    else:
        c[part + "_ref_sql_ns"] += fixed
    return c


def summarize(c):
    """Compare observed time and fixed per-step prices. Store ns until presentation."""
    avg = lambda key: (c[key + "_1_ns"] + c[key + "_2_ns"]) / 2
    saved, added = avg("saved_final"), avg("added_joint")
    common = avg("common_final") - avg("common_joint")
    pooled = (avg("common_final") + avg("common_joint")) / 2
    check(c["final"] - c["joint"] == c["saved"] - c["added"] ==
          c["tool_hits"] + c["new_whole_steps"] - c["lost_whole_steps"], "count split")
    check(c["common"] + c["saved"] + c["added"] + c["neither"] == c["steps"]
          and c["lost_whole_steps"] == c["added"] + c["recovered_after_loss"], "lost answers")
    check(avg("final") - avg("joint") == saved - added + common, "backend split")
    check(c["final_ref_sql_ns"] - c["joint_ref_sql_ns"] ==
          c["saved_ref_sql_ns"] - c["added_ref_sql_ns"], "reference split")
    result = dict(counts_and_ns=dict(c), saved_calls=c["saved"] - c["added"],
                  saved_backend_ns=saved, added_backend_ns=added, common_saving_ns=common,
                  final_backend_ns=avg("final"), joint_backend_ns=avg("joint"),
                  fixed_backend_final_ns=pooled + saved, fixed_backend_joint_ns=pooled + added,
                  fixed_backend_saving_ns=saved - added,
                  untimed_added_backend_ns=c["added_untimed_backend_sum_ns"] / 2,
                  untimed_saved_backend_ns=c["saved_untimed_backend_sum_ns"] / 2,
                  timed_reference_saving_ns=c["final_ref_sql_ns"] - c["joint_ref_sql_ns"])
    if c["joint"]:
        result.update(joint_backend_ns_per_written_tool_byte=avg("joint") / c["joint_tool_bytes"],
                      joint_mean_entry_bytes=c["joint_tool_bytes"] / c["joint"],
                      joint_mean_call_ns=avg("joint") / c["joint"])
    if c["requests"]:
        batch = avg("final_batch") - avg("joint_batch")
        result.update(batch_saving_ns=batch, outside_backend_saving_ns=batch - saved + added - common,
                      final_batch_ns=avg("final_batch"), joint_batch_ns=avg("joint_batch"))
    return result


def step_times(events, i, name, step):
    if events[0]["final"]:
        return ()
    if events[0]["tools"][i]:
        check(name == "joint" and all(not e["ns"][i] and e["sql"][i] is None for e in events),
              "charged a cache hit")
        return ()
    check(all(e["ns"][i] > 0 and (e["sql"][i] is None) == (step["sql_ms"] is None)
              for e in events), "inconsistent timing coverage")
    return tuple(e["ns"][i] for e in events)


def account(r, t, events, pools, pending, totals, tools, changed):
    rid, day = r["id"], r["at"][:10]
    steps = [s for s in t["steps"] if s["sql_calls"]]
    encoded = pack(payload(t["status"], t["derived"], steps))
    output = sha256(encoded).hexdigest()
    totals["requests"] += 1
    for arm, pair in events.items():
        first = pair[0]
        for e in pair:
            check(e["id"] == rid and e["sha"] == output and e["final"] == first["final"] and
                  e["tools"] == first["tools"], "output or hit drift " + rid)
            check(len(e["ns"]) == len(e["tools"]) == len(e["sql"]) ==
                  (0 if e["final"] else len(steps)), "wrong path")
        totals[arm + "_whole"] += int(bool(first["final"]))
    if not steps:
        check(t["status"] == "denied" and not any(p[0]["final"] for p in events.values()), "denial")
        return
    arrival = r["mode"] == "arrival"
    version = (day, int(steps[0]["snapshot"].rsplit("/", 1)[1])) if arrival else day
    context = [r["tenant"], "wiki", r["object"], r["mode"], version]
    key = pack(["answer", context, r["intent"], r["params"], r["steps"]])
    for arm, pool in pools.items():
        if arrival:
            pool.advance(version)
        check(pool.get(key)[1] == events[arm][0]["final"], "whole source " + rid)
    f, j = (events[a][0] for a in ARMS)
    lost, new = bool(f["final"] and not j["final"]), bool(j["final"] and not f["final"])
    eviction = None
    if lost:
        eviction = pools["joint"].displaced[key]
        totals["lost_whole"] += 1
        totals["lost_after_" + eviction["triggering_insert"]["kind"]] += 1
    for i, step in enumerate(steps):
        name = step["tool"]
        k = pack(["tool", context, name, tool_args(r, i, steps)])
        blob = pack(view(step))
        size = len(k) + len(blob)
        hit = None
        if not j["final"]:
            _, hit = pools["joint"].get(k)
            check(hit == j["tools"][i], "tool source " + rid)
            if not hit:
                check(size <= LIMIT, "oversize requires separate byte accounting")
                pending.append(("joint", k, blob, rid, arrival))
        ns = {arm: step_times(events[arm], i, arm, step) for arm in ARMS}
        c = measure(step, ns, size)
        c.update(tool_hits=int(bool(hit)), lost_whole_steps=int(lost), new_whole_steps=int(new),
                 recovered_after_loss=int(lost and bool(hit)))
        if lost or new or hit:
            changed.append(dict(id=rid, index=i, tool=name, intent=r["intent"], scope=r["object"],
                                params=r["params"], final_hit=f["final"], joint_hit=j["final"],
                                tool_hit=hit, displaced=eviction, tool_bytes=size, answer_bytes=len(key)+len(encoded),
                                reference_sql_ms=step["sql_ms"], backend_ns=ns,
                                component=component(bool(ns["final"]), bool(ns["joint"]))))
        totals.update(c)
        tools[name].update(c)
    for arm in ARMS:
        if not events[arm][0]["final"]:
            pending.append((arm, key, encoded, rid, arrival))


def daily(inputs, day, rows, tools, changed):
    blocks = inputs.blocks(day)
    pools = {arm: TracedPool() for arm in ARMS}
    counts = Counter()
    plans = []
    readers = {k: iter(b["events"]) for k, b in blocks.items()}
    for _, bucket in groupby(rows, key=lambda item: item[0]["at"]):
        pending = []
        for r, t in bucket:
            plans.append(r)
            events = {arm: [next(readers[arm, i]) for i in (1, 2)] for arm in ARMS}
            account(r, t, events, pools, pending, counts, tools, changed)
        for arm, *args in pending:
            pools[arm].put(*args)
    signature = sha256(pack(plans)).hexdigest()
    for (arm, i), b in blocks.items():
        pool = pools[arm]
        check(signature == b["input_sha256"] and len(b["events"]) == len(plans), "unmatched requests")
        check(b["pools"] == [dict(peak=pool.peak, end=pool.size, **pool.stats)], "LRU bytes " + day)
        counts[f"{arm}_batch_{i}_ns"] = b["elapsed_ns"]
        if i == 1:
            for kind, n in pool.writes.items():
                counts[arm + "_written_" + kind + "_bytes"] = n
            counts[arm + "_evictions"] = pool.stats["evicted"]
    check(counts["joint_written_tool_bytes"] == counts["joint_tool_bytes"], "tool write charge")
    return counts


def diagnose():
    inputs = Inputs()
    totals, tools, days, changed = Counter(), defaultdict(Counter), {}, []
    for day, rows in groupby(inputs.rows(), key=lambda item: item[0]["at"][:10]):
        c = daily(inputs, day, rows, tools, changed)
        days[day] = summarize(c)
        totals.update(c)
    base = inputs.a["counters"]["wiki"]
    check(len(days) == 28 and totals["requests"] == base["requests"] and totals["steps"] == base["baseline_sql"],
          "incomplete month")
    for arm in ARMS:
        check(totals[arm] == base[arm + "_sql"] and totals[arm + "_whole"] == base[arm + "_whole"],
              "baseline mismatch")
        for n in (1, 2):
            official = inputs.b["totals"][f"round/{n}/wiki/{arm}"]
            check(totals[arm] == official["calls"] and totals[arm + "_untimed"] == official["untimed"]
                  and totals[f"{arm}_{n}_ns"] == official["backend_ns"]
                  and totals[f"{arm}_batch_{n}_ns"] == official["batch_ns"], "round mismatch")
        for name, c in tools.items():
            ref = inputs.a["by_tool"][name]
            check(c[arm] == ref.get(arm, 0) and c[f"{arm}_1_ns"] == ref.get(arm + "_backend_ns", 0)
                  and abs(c[arm + "_ref_sql_ns"] - ref.get(arm + "_fixed_weight_ms", 0) * 1e6) < 1,
                  "tool mismatch " + name)
    tools = {k: summarize(v) for k, v in tools.items()}
    result = summarize(totals)
    edit = tools[EDIT]
    edits = [e for e in changed if e["tool"] == EDIT]
    scopes = defaultdict(Counter)
    for e in edits:
        if e["component"] == "added":
            scopes[e["scope"]].update(calls=1, backend_ns=sum(e["backend_ns"]["joint"])/2)
    check(sum(s["backend_ns"] for s in scopes.values()) == edit["added_backend_ns"], "edit scope")
    result.update(edit_neighbors=edit, edit_share_of_added_backend=edit["added_backend_ns"]/result["added_backend_ns"],
                  edit_share_of_joint_backend=edit["joint_backend_ns"]/result["joint_backend_ns"],
                  edit_added_by_scope=dict(scopes),
                  untimed_tools=sorted(k for k, v in tools.items() if v["counts_and_ns"].get("joint_untimed")),
                  faster_days=sum(d["batch_saving_ns"] > 0 for d in days.values()))
    result["method"] = [
        "One signed Wikimedia timeline. Counts are per pass. Backend and batch times are two-round averages in ns. Raw _1_ns and _2_ns fields are individual rounds. _sum_ns sums both rounds. Unlisted counts are zero.",
        "Saved: only final executes. Added: only joint executes. Common: both execute. Neither includes tool recovery.",
        "Fixed backend cost pools all measured invocations of the same request and step over both orders and arms. Exclusive steps have only one executing arm. This is descriptive, not an independent latency estimate.",
        "Reference SQL weights use the same request and step of the no-cache trace. Missing SQL timers are excluded; those calls remain in backend times.",
        "Outside backend = batch minus timed backend calls, including permission, lookup, serialization and loop costs.",
        "Joint cost/byte divides mean observed backend time by charged tool key and value bytes on misses. Final tool bytes are hypothetical. Answer charges are separate.",
        "The triggering insert is the last immediate evictor in the joint LRU. This does not isolate the counterfactual effect of excluding that insert.",
    ]
    return inputs.hashes, {"summary.json": result, "by_tool.json": tools, "by_day.json": days,
                           "changed.jsonl.gz": changed, "edit_neighbors.json": edits}


def pin(path, blob, seal):
    if seal and not path.exists():
        with path.open("xb") as out:
            out.write(blob)
    check(path.read_bytes() == blob, "sealed output differs " + path.name)
    return sha256(blob).hexdigest()


def run(seal=False):
    inputs, reports = diagnose()
    if seal:
        OUT.mkdir(exist_ok=True)
    outputs = {}
    for name, data in reports.items():
        if name.endswith(".gz"):
            buf = BytesIO()
            with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=6, mtime=0) as f:
                for e in data:
                    f.write(pack(e) + b"\n")
            blob = buf.getvalue()
        else:
            blob = json.dumps(data, indent=2, sort_keys=True, allow_nan=False).encode() + b"\n"
        outputs[name] = pin(OUT / name, blob, seal)
    code = {p: digest(ROOT / "policies" / p) for p in ("lru_diagnosis.py", "test_diagnosis.py")}
    manifest = dict(inputs=inputs, outputs=outputs, code=code)
    pin(OUT / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True).encode() + b"\n", seal)
    return reports["summary.json"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seal", action="store_true", help="Create missing files only, never replace.")
    print(json.dumps(run(parser.parse_args().seal), indent=2))
