"""Prior days' miss service measurements from a fixed final-only LRU logger."""
from collections import defaultdict
from statistics import median, fmean
from pathlib import Path
from cachebench.dispatch import OUT as PRIOR, HISTORY, plans, read, name, data, digest, check
from unified.generate import save

HERE = Path(__file__).resolve().parent
OUT = HISTORY/"results/policy_feb_v5"
CAL = OUT/"calibration.json"


def estimates(samples):
    if not samples:
        return dict(n=0, median=1., mean=1.)
    return dict(n=len(samples), median=median(samples), mean=fmean(samples))


def build():
    ref = data(PRIOR/"summary.json")
    files = {Path(k).name:(PRIOR/k, sha) for k,sha in ref["blocks"].items()}
    result = {}
    samples = defaultdict(lambda: defaultdict(list))
    for (host,day),rows in sorted(plans().items()):
        values = samples[host]
        result[host+"_"+day] = dict(**estimates([x for v in values.values() for x in v]),
                                     by_tool={t:estimates(v) for t,v in values.items()})
        p,h = files[name(host,day,"final")]
        check(digest(p)==h, "logger drift")
        for r,e in zip(rows,read(p)["events"],strict=True):
            check(r["id"]==e["id"] and all(t>0 for t in e["ns"]), "logger order")
            for i,ns in enumerate(e["ns"]):
                values[r["steps"][i]].append(ns/1e6)
    return dict(source=digest(PRIOR/"summary.json"), code=digest(Path(__file__)),
                definition="Earlier days of first final-only LRU, per host; full observed tool service ms",
                daily=result)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    save(CAL, build())
