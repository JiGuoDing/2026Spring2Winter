"""Cold execution and reference runs for web loss across 35 consecutive days."""
from datetime import date
from hashlib import sha256
from pathlib import Path
import json
import sys
from seasonal.peak_run import DAYS,DAY,week,digest,remote,ROOT,RESULTS,read,write
from seasonal.weekday_run import OLD,source,REMOTE
from briefing.decline_worker import RANK,DETAIL,check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"briefing_decline"
WORKER = HERE/"decline_worker.py"
SQL = {k:HERE/"sql"/(k+".sql") for k in (RANK,DETAIL)}


def span(d):
    w = week(d)
    w["start"] = str(date.fromisoformat(w["start"])-28*DAY)
    return w


def payload(mode,d=None):
    check(mode in ("both","rank","verify"),"Mode")
    pins = {}
    known = read(OLD)["inputs"]
    prev = read(RESULTS/"priorHistory01.json")
    before = prev.get("report",prev)["days"]
    spans = []
    for day in ([d] if d else DAYS):
        w = span(day)
        if spans and spans[-1]["start"]==w["start"]:
            continue
        spans.append(w)
        for i in range(35):
            key = (date.fromisoformat(w["start"])+i*DAY).strftime("%Y%m%d")
            if key in known:
                pins[key] = known[key]
            else:
                data = read(source(key))
                check(data["host"]=="gpu04","Log owner")
                pins[key] = dict(sha256=data["hashes"][f"phase2_20261225/partitions/views/{key}.parquet"],
                                 rows=before[key]["rows"],visits=before[key]["visits"])
    return dict(root=REMOTE,sql={k:v.read_text(encoding="utf8") for k,v in SQL.items()},
                spans=spans,views=pins,mode=mode)


def sig(p):
    return dict(worker=digest(WORKER),payload=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest())


def capture(mode):
    check(mode in ("both","verify"),"Capture mode")
    dest = OUT/("measurements.json" if mode=="both" else "reference.json")
    if dest.exists():
        raise FileExistsError(dest)
    obj = payload(mode)
    pins = sig(obj)
    data = remote(WORKER,obj)
    check([r["span"] for r in data]==obj["spans"] and pins==sig(payload(mode)),"Missing data or drift")
    OUT.mkdir(exist_ok=True)
    write(dest,dict(host="gpu04",**pins,windows=data))


if __name__=="__main__":
    capture(sys.argv[1])
