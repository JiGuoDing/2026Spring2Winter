"""Describe overlap of two whole-site rankings without creating any requests."""
from datetime import date,timedelta
from seasonal.peak_run import RESULTS,OUT,digest,read
from seasonal.peak_worker import check


def verified(folder,name):
    path = folder/name
    check(digest(path)==read(folder/"manifest.json")["files"][name],"Evidence drift")
    return read(path)["windows"]


def compare():
    rows = []
    for now,old in zip(verified(OUT,"measurements.json"),verified(RESULTS/"longscan_web","reference.json"),strict=True):
        w = now["span"]
        check(w["stop"]==old["span"]["stop"] and date.fromisoformat(w["start"])==
              date.fromisoformat(old["span"]["start"])+timedelta(days=7),"Different recent week")
        sustained = {r[0]:r for r in old["rows"]["web_sustained"]}
        peaks = {r[0]:r for r in now["reference"]["rank"]}
        shared = sorted(sustained.keys() & peaks.keys())
        check(len(peaks)==len(sustained)==20 and all(sustained[k][2]==peaks[k][5] for k in shared),
              "Inconsistent web total")
        rows.append(dict(start=w["start"],shared_ids=shared,shared=len(shared),
                         shared_majority_day=sum(2*peaks[k][2]>peaks[k][5] for k in shared),
                         peak_majority_three_hours=sum(2*r[3]>r[4] for r in now["reference"]["hours"])))
    return rows


if __name__=="__main__":
    for row in compare():
        print(row)
