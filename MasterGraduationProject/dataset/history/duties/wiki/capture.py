"""Measure one new query per original, signed rank, one connection at a time."""
from datetime import date
from pathlib import Path

from duties.wiki import worker
from expanded.wiki import _digest
from followup import peak_context as prior
from longscan.site_run import ROOT,RESULTS,REMOTE,digest,remote
from longscan.web import read,write
from seasonal.peak_worker import check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"duties_wiki"
WORKER = HERE/"worker.py"
SQL = HERE/"sql/peak_peer_context.sql"
SOURCE = RESULTS/"longscan_web/report.json"
WEEKS = prior.WEEKS


def payload(w,rank,audit):
    known = read(SOURCE)["inputs"]
    keys = [d.strftime("%Y%m%d") for d in worker.days(date.fromisoformat(w["start"]),rank)]
    return dict(span=w,rank=rank,views={k:known[k]["sha256"] for k in keys},audit=audit,
                root=REMOTE,sql=SQL.read_text(encoding="utf8"))


def pins(args):
    return dict(worker_sha256=digest(WORKER),sql_sha256=digest(SQL),request_sha256=_digest(args),
                parent_sha256=_digest(args["rank"]),sources=args["views"])


def capture():
    data = prior.verify()
    OUT.mkdir(exist_ok=True)
    for start,parent in zip(WEEKS,data["parents"],strict=True):
        w = prior.calendar(start)
        query = payload(w,parent["first"],True)
        expected = pins(query)
        target = OUT/(start+".json")
        if not target.exists():
            check(not (OUT/"manifest.json").exists(),"Incomplete signed evidence")
            response, = remote(WORKER,query)
            measured = response["tools"][worker.TOOL]
            check(response["span"]==w and measured["rows"]==measured["reference"] and
                  expected==pins(query),"Incomplete verification")
            write(target,dict(host="gpu04",pins=expected,record=response))
        check(read(target)["pins"]==expected,"Do not replace an earlier measurement")


if __name__=="__main__":
    capture()
