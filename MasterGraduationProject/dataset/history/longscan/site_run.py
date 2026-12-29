"""Capture real full-site SQL measurements on the dedicated archive host."""
from datetime import date, timedelta
import json
from hashlib import sha256
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT/"results"
OUT = RESULTS/"longscan_web"
REMOTE = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
DAY = timedelta(days=1)
DAYS = [date(2025,2,i) for i in range(1,29)]


def span(day):
    cutoff = day-DAY
    stop = cutoff-cutoff.weekday()*DAY
    return dict(start=str(stop-14*DAY),stop=str(stop),asof=str(day))


def config():
    weeks = {}
    for day in DAYS:
        w = span(day)
        weeks.setdefault(w["start"],w)
    a = json.loads((RESULTS/"febdays540.json").read_bytes())["report"]["inputs"]
    before = json.loads((RESULTS/"priorHistory01.json").read_bytes())
    before = before.get("report",before)["days"]
    views = {}
    for week in weeks.values():
        for i in range(14):
            key = (date.fromisoformat(week["start"])+i*DAY).strftime("%Y%m%d")
            if key in a["days"]:
                info = a["days"][key]
            else:
                receipt = json.loads((ROOT/"private/logs"/f"gpu04_daily_{key}.json").read_bytes())
                # Prior history's source identifies the compressed input, not the Parquet file.
                pin = receipt["hashes"][f"phase2_20261225/partitions/views/{key}.parquet"]
                info = dict(before[key],sha256=pin)
            views[key] = {k:info[k] for k in ("rows","visits","sha256")}
    sql = {p.stem:p.read_text(encoding="utf8") for p in sorted((HERE/"sql").glob("web_*.sql"))}
    return dict(spans=list(weeks.values()),root=REMOTE,views=views,sql=sql,
                events={"2025-01":a["jan"],"2025-02":a["feb"]})


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def remote(worker,payload):
    body = ("PAYLOAD="+repr(payload)+"\n"+worker.read_text(encoding="utf8")).encode()
    cmd = ["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=15","-o","ServerAliveInterval=15",
           "gpu04",f"cd {REMOTE} && exec nice -n 18 env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python -I -B -u -"]
    result = []
    proc = subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    proc.stdin.write(body)
    proc.stdin.close()
    for line in proc.stdout:
        item = json.loads(line)
        if "span" in item:
            print(item["span"], {k:round(v["ns"]/1e6,2) for k,v in item.get("tools",{}).items()},flush=True)
        result.append(item)
    if proc.wait()!=0:
        raise RuntimeError("Remote check failed")
    return result


def capture():
    dest = OUT/"measurements.json"
    if dest.exists():
        raise FileExistsError(dest)
    worker = HERE/"site_worker.py"
    p = config()
    reports = remote(worker,p)
    days = reports.pop()
    if [r["span"] for r in reports]!=p["spans"] or set(days["days"])!=set(p["views"]):
        raise ValueError("Coverage")
    obj = dict(host="gpu04",request_sha256=sha256(json.dumps(p,sort_keys=True).encode()).hexdigest(),
               worker_sha256=digest(worker),windows=reports,**days)
    OUT.mkdir(exist_ok=True)
    with dest.open("x",encoding="utf8",newline="\n") as f:
        json.dump(obj,f,indent=2,ensure_ascii=False)
        f.write("\n")


if __name__=="__main__":
    capture()
