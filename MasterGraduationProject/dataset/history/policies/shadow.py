"""Audit all six lookup paths without supplying any trace results to the live runner."""
from collections import Counter, defaultdict
from pathlib import Path
from cachebench.dispatch import OUT as OLD, check, data, digest, pack
from cachebench.shadow import Recorded, by_day, decisions, expected, version_events
from policies.calibrate import CAL, OUT, build
from policies.dispatch import evidence, order
from policies.run import measure
from unified.generate import save

SHADOW = OUT/"shadow.json"


def verify():
    meta = evidence()
    logger = build()
    check(data(CAL) == logger, "calibration mismatch")
    events = version_events()
    old = data(OLD/"shadow.json")
    checks, total = {}, defaultdict(Counter)
    for host, day, rows, ref in by_day():
        dates = host+"_"+day
        backend = Recorded(ref, events)
        oracle = {k:expected(s) for k,s in ref.items()}
        for label in sorted(order(day)[:6]):
            _, policy, arm = label.split("_")
            record = measure(rows, backend, label, logger["daily"][dates])
            item = dict(decisions=decisions(record), pools=record["pools"])
            checks[dates+"_"+label[3:]] = item
            if policy == "lru":
                check(item == old["checks"][dates+"_"+arm], "LRU drift")
            c = total[host+"_"+label[3:]]
            for r,e in zip(rows, record["events"], strict=True):
                uid = r["id"]
                check(uid == e["id"] and oracle[uid] == e["sha"], "wrong delivery")
                c["requests"] += 1
                c["answer_hits"] += int(e["final"] is not None)
                c["tool_hits"] += sum(k is not None for k in e["tools"])
                c["calls"] += e["tools"].count(None)
                for i,k in enumerate(e["tools"]):
                    if k is not None:
                        continue
                    t = ref[uid]["steps"][i]
                    if t["sql_ms"] is not None:
                        c["fixed_sql_ms"] += t["sql_ms"]
                    else:
                        c["untimed"] += 1
                    if t["tool"] == "rolling/edit_neighbors":
                        c["edit_neighbors"] += 1
        if host == "gpu05":
            print(day, flush=True)
    check(len(checks)==336 and sum(v["requests"] for v in total.values()) == 6*50101, "coverage")
    save(SHADOW,dict(build=meta, code=digest(Path(__file__)), checks=checks, totals=dict(total),
                     note="Logical decisions from signed no-cache records; no measured policy times."))


if __name__ == "__main__":
    verify()
