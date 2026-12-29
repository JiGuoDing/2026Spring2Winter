"""Audit independently available same-weekday traffic for each observed peak day."""
from hashlib import sha256
import json
from longscan.site_run import REMOTE
from seasonal.peak_run import HERE,ROOT,RESULTS,read,write,remote,digest
from seasonal.weekday_worker import TOOL,check,days

OUT = RESULTS/"seasonal_weekdays"
WORKER = HERE/"weekday_worker.py"
SQL = HERE/"sql"/(TOOL+".sql")
OLD = RESULTS/"longscan_web/report.json"
PARENT = RESULTS/"seasonal_web/measurements.json"


def source(key):
    return ROOT/"private/logs"/f"gpu04_daily_{key}.json"


def windows():
    check(digest(PARENT)==read(PARENT.parent/"manifest.json")["files"][PARENT.name],"Parent drift")
    return [[a["span"],a["reference"]["rank"]] for a in read(PARENT)["windows"]]


def payload(ranks,audit):
    pins = {}
    known = read(OLD)["inputs"]
    for w,rank in ranks:
        for d in days(rank):
            key = d.strftime("%Y%m%d")
            if key in known:
                pins[key] = known[key]["sha256"]
            else:
                obj = read(source(key))
                check(obj["host"]=="gpu04","Unexpected log host")
                pins[key] = obj["hashes"][f"phase2_20261225/partitions/views/{key}.parquet"]
    return dict(root=REMOTE,sql=SQL.read_text(encoding="utf8"),windows=ranks,audit=audit,views=pins)


def pins(p):
    return dict(worker_sha256=digest(WORKER),payload_sha256=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest())


if __name__=="__main__":
    dest = OUT/"measurements.json"
    if dest.exists():
        raise FileExistsError(dest)
    p = payload(windows(),True)
    sig = pins(p)
    rows = remote(WORKER,p)
    check([r["span"] for r in rows]==[x[0] for x in p["windows"]] and sig==pins(payload(windows(),True)),"Drift")
    OUT.mkdir(exist_ok=True)
    write(dest,dict(host="gpu04",**sig,windows=rows))
