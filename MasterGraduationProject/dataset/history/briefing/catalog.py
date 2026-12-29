"""Bind four additional business goals to the existing catalog. No demand estimates."""
from hashlib import sha256
import json
from seasonal import catalog as previous
from seasonal.peak_run import DAYS,ROOT,RESULTS,digest,read,write
from briefing import workflows as w
from briefing.decline_run import HERE,check

OUT = RESULTS/"briefing_catalog.json"


def comparisons():
    windows = w.after.verify()["windows"]
    details = [r for window in windows for r in window["tools"][w.after.TOOL]["rows"]]
    check(len(details)==80,"Incomplete follow-up")
    complete = [r for r in details if r[8] is not None and r[10] is not None]
    return dict(positions=len(details),both_available=len(complete),
                week_up=sum(r[8]>0 for r in complete),week_down=sum(r[8]<0 for r in complete),
                week_up_last_three_down=sum(r[8]>0 and r[10]<0 for r in complete),
                week_down_last_three_up=sum(r[8]<0 and r[10]>0 for r in complete))


def build():
    base = read(previous.OUT)
    check(base==previous.build() and base["count"]==50101 and set(base["paths"])==set(w.prior.PATHS),
          "Previous release")
    files = [previous.OUT,RESULTS/"seasonal_distribution.json",HERE/"workflows.py",HERE/"catalog.py"]
    host_files = read(files[1])["index"]["files"]
    check(set(host_files)=={"gpu04","gpu05"} and all(items["results/seasonal_catalog.json"]==
          [files[0].stat().st_size,digest(files[0])] for items in host_files.values()),"Earlier distribution")
    for folder in (w.decline.OUT,w.after.OUT,w.filings.OUTPUT):
        proof = folder/"manifest.json"
        files.append(proof)
        manifest = read(proof)
        for k,location in (("inputs",ROOT),("files",folder)):
            for path,value in manifest[k].items():
                check(digest(location/path)==value,"Source or result drift: "+path)
    report = w.decline.verify()
    check(report==read(w.decline.OUT/"report.json"),"Traffic results")
    comparison = comparisons()
    audit = read(w.filings.OUTPUT/"audit.json")
    counters = audit["results"][w.filings.USABILITY]
    check(audit["original_requests_scanned"]==base["count"] and audit["covered_days"]==28 and
          counters["mismatches"]==0 and audit["parent_reexecuted"] and
          counters["denied"]+counters["verified_sql"]+counters["no_key"]==counters["requests"]==2089,
          "Filing coverage")
    registry = base["paths"].copy()
    follow = {k:list(v) for k,v in base["followups"].items()}
    for goal,path in w.NEW.items():
        scope = "all" if goal==w.filings.USABILITY else w.decline.SCOPE
        text = sha256()
        dates = set()
        examples = {}
        for day in DAYS:
            at = f"{day}T00:00:00Z"
            options = [{}]
            if goal==w.after.TOOL:
                options = [dict(week_start=start) for start in w.after.WEEKS
                           if w.after.calendar(start)["detail_asof"]<=str(day)]
            for params in options:
                dates.add(str(day))
                args = (goal,scope,params,at,"alpha")
                zh,en = [w.request(*args,lang) for lang in ("zh","en")]
                check(zh[1]==en[1] and zh[1]["steps"]==list(path),"Inconsistent language")
                if goal==w.after.TOOL:
                    parent = w.prepare(w.after.RANK,*args[1:])
                    check(zh[0]["text"].startswith(parent["text"]["zh"]) and
                          en[0]["text"].startswith(parent["text"]["en"]),"Historical parent")
                text.update(json.dumps([zh,en],sort_keys=True,ensure_ascii=False).encode())
                examples.setdefault(params.get("week_start","default"),
                                    dict(day=str(day),params=params,zh=zh[0]["text"],en=en[0]["text"]))
        check(len(dates)==(25 if goal==w.after.TOOL else 28),"Unexpected clock coverage")
        registry[goal] = dict(steps=list(path),example_object=scope,examples=examples,
                              bilingual_days=len(dates),wording_sha256=text.hexdigest())
        if len(path)==2:
            follow.setdefault(path[0],[]).append(goal)
    check({p.name for p in (HERE/"sql").glob("*.sql")}==
          {p.name for p in [*w.decline.SQL.values(),w.after.SQL,*w.filings.PATHS.values()]},"SQL inventory")
    check(set(registry)==set(w.PATHS) and sum(map(len,follow.values()))==23,"Missing path")
    return dict(count=base["count"],inputs={p.relative_to(ROOT).as_posix():digest(p) for p in files},
                paths=registry,new_goals=list(w.NEW),followups=follow,followup_goals=sum(map(len,follow.values())),
                original_business_sql=base["original_business_sql"],business_sql=base["business_sql"]+len(w.NEW),
                peak_comparison=comparison,cache_measured=False,new_requests=0,reports_generated=False,
                note="Verified computations only. No new traffic or model output. Historical peak IDs are computed, not given.")


if __name__=="__main__":
    report = build()
    check(report["business_sql"]==102 and report["original_business_sql"]==74,"SQL count")
    write(OUT,report)
    print(report["business_sql"],report["followup_goals"],report["peak_comparison"])
