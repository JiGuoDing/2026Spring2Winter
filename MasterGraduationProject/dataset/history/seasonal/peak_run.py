"""Input identity and measurements for weekly peaks. No policy or cache is loaded."""
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from longscan.site_run import ROOT,RESULTS,DAY,DAYS,span,remote,config,digest
from longscan.web import read,write
from seasonal.peak_worker import RANK,HOURS,check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"seasonal_web"
WORKER = HERE/"peak_worker.py"


def week(d):
    w = span(d)
    w["start"] = str(date.fromisoformat(w["stop"])-7*DAY)
    return w


def payload(day=None,detail=True):
    previous = config()
    original = read(RESULTS/"longscan_web/report.json")["inputs"]
    check(original==previous["views"],"View manifest drift")
    spans = []
    for d in ([day] if day else DAYS):
        w = week(d)
        if not spans or spans[-1]["start"]!=w["start"]:
            spans.append(w)
    views = {(date.fromisoformat(w["start"])+i*DAY).strftime("%Y%m%d") for w in spans for i in range(7)}
    sql = {k:(HERE/"sql"/(k+".sql")).read_text(encoding="utf8") for k in (RANK,HOURS)}
    return dict(sql=sql,spans=spans,views={k:original[k] for k in sorted(views)},root=previous["root"],
                detail=detail,reference=day is None)


def pins(p):
    return dict(worker_sha256=digest(WORKER),payload_sha256=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest())


def capture():
    path = OUT/"measurements.json"
    if path.exists():
        raise FileExistsError(path)
    p = payload()
    signatures = pins(p)
    rows = remote(WORKER,p)
    check([r["span"] for r in rows]==p["spans"] and signatures==pins(payload()),"Capture drift")
    OUT.mkdir(exist_ok=True)
    write(path,dict(host="gpu04",**signatures,windows=rows))


if __name__=="__main__":
    capture()
