"""Measure the same archived decline cohort under two questions and clocks."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from briefing import decline
from briefing.decline_run import ROOT,RESULTS,DAY,REMOTE,read,write,remote,digest,payload
from revisit.recovery_worker import HOURS,NEXT,check

HERE = Path(__file__).resolve().parent
WORKER = HERE/"recovery_worker.py"
SQL = {k:HERE/"sql"/f"{k}.sql" for k in (HOURS,NEXT)}
OUT = RESULTS/"revisit_recovery"
RANK,SCOPE = decline.RANK,decline.SCOPE


def calendar():
    result = {}
    for w in payload("rank")["spans"]:
        end = date.fromisoformat(w["stop"])
        k = str(end-7*DAY)
        result[k] = dict(w,week_start=k,detail_asof=str(end+8*DAY))
    return result


WINDOWS = calendar()


def plan(windows,audit):
    known = payload("rank")["views"]
    pins = {}
    for w,_,goals in windows:
        for i in range(42 if NEXT in goals else 35):
            day = (date.fromisoformat(w["start"])+i*DAY).strftime("%Y%m%d")
            pins[day] = known[day]["sha256"]
    return dict(root=REMOTE,windows=windows,sql={k:path.read_text(encoding="utf8") for k,path in SQL.items()},
                views=pins,audit=audit)


def archive():
    rows = read(decline.OUT/"measurements.json")["windows"]
    return [[w,r["tools"][RANK]["rows"],[HOURS,NEXT] if w["detail_asof"]<="2025-02-28" else [HOURS]]
            for w,r in zip(WINDOWS.values(),rows,strict=True)]


def pins(p):
    return dict(worker=digest(WORKER),payload=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest())


def capture():
    dest = OUT/"measurements.json"
    if dest.exists():
        raise FileExistsError(dest)
    windows = archive()
    p = plan(windows,True)
    before = pins(p)
    timings = []
    for w,rank,_ in windows:
        first = decline.execute(RANK,{},w["asof"]+"T00:00:00Z","alpha",SCOPE)
        check(first["verified"] and first["first"]==rank,"Changed cohort")
        timings.append(dict(ns=first["first_ns"],calls=first["sql_calls"]))
    observed = remote(WORKER,p)
    check([r["span"] for r in observed]==list(WINDOWS.values()) and before==pins(plan(archive(),True)),
          "Incomplete capture or drift")
    OUT.mkdir(exist_ok=True)
    write(dest,dict(host="gpu04",**before,parent=timings,windows=observed))


if __name__=="__main__":
    capture()
