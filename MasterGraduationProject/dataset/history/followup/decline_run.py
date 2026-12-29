"""Use verified historical parent results to measure the incremental computations."""
import json
from hashlib import sha256
from pathlib import Path
from datetime import date
from longscan.site_run import ROOT,RESULTS,DAY,REMOTE,remote,digest
from longscan.web import read,write
from revisit import recovery as prior
from followup.decline_worker import CHANNEL,FORTNIGHT,DAYS,check

HERE = Path(__file__).resolve().parent
WORKER = HERE/"decline_worker.py"
SQL = {k:HERE/"sql"/f"{k}.sql" for k in DAYS}
OUT = RESULTS/"followup_decline"
RANK,SCOPE = prior.RANK,prior.SCOPE


def window(week,tool):
    w = prior.WINDOWS[week]
    due = date.fromisoformat(w["start"])+(DAYS[tool]+1)*DAY
    return dict(week_start=week,start=w["start"],stop=w["stop"],asof=w["asof"],due=str(due))


def keys(w,tool):
    return [(date.fromisoformat(w["start"])+i*DAY).strftime("%Y%m%d") for i in range(DAYS[tool])]


def jobs():
    return [[window(w["week_start"],t),t,rank] for w,rank,_ in prior.archive() for t in DAYS
            if window(w["week_start"],t)["due"]<"2025-03-01"]


def payload(items,audit):
    source = read(prior.OUT/"report.json")["views"]
    return dict(root=REMOTE,jobs=items,views={d:source[d] for w,t,_ in items for d in keys(w,t)},
                sql={t:SQL[t].read_text(encoding="utf8") for _,t,_ in items},audit=audit)


def signed(p):
    return dict(worker=digest(WORKER),payload=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest(),
                parent=digest(prior.decline.OUT/"measurements.json"))


def capture():
    dest = OUT/"measurements.json"
    if dest.exists():
        raise FileExistsError(dest)
    prior.verify()
    p = payload(jobs(),True)
    pins = signed(p)
    observed = []
    for job in p["jobs"]:
        # One SSH session per question. Preserve verified windows across transport interruptions.
        query = payload([job],True)
        tag = signed(query)
        key = sha256(json.dumps(tag,sort_keys=True).encode()).hexdigest()
        receipt = ROOT/"private/logs"/f"followup_{key}.json"
        if not receipt.exists():
            row, = remote(WORKER,query)
            check(row["span"]==job[0] and row["days"]==keys(job[0],job[1]),"Wrong window")
            write(receipt,dict(pins=tag,result=row))
        saved = read(receipt)
        check(saved["pins"]==tag,"Capture drift")
        observed.append(saved["result"])
    check([r["span"] for r in observed]==[w for w,t,r in p["jobs"]] and pins==signed(payload(jobs(),True)),
          "Incomplete capture or drift")
    OUT.mkdir(exist_ok=True)
    write(dest,dict(host="gpu04",**pins,windows=observed))


if __name__=="__main__":
    capture()
