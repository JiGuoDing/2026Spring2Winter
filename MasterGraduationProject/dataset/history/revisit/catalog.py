"""Extend the tool catalog. Never interpret eligible dates as request frequency."""
from hashlib import sha256
import json
from briefing import catalog as previous
from seasonal.peak_run import DAYS,ROOT,RESULTS,digest,read,write
from revisit import workflows as w,observations
from revisit.recovery import HERE,check
from revisit.workflows import loss,peak

OUT = RESULTS/"revisit_catalog.json"


def options(goal):
    if goal==peak.TOOL:
        return {k:peak.calendar(k)["detail_asof"] for k in peak.WEEKS}
    return {k:item["asof" if goal==loss.HOURS else "detail_asof"] for k,item in loss.WINDOWS.items()}


def describe(goal,path):
    dates = set()
    examples = {}
    text = sha256()
    for d in DAYS:
        for start,asof in options(goal).items():
            if asof>str(d):
                continue
            args = (loss.SCOPE,dict(week_start=start),f"{d}T00:00:00Z","alpha")
            parent = w.prepare(path[0],*args)
            zh,en = [w.request(goal,*args,lang) for lang in ("zh","en")]
            check(zh[1]==en[1] and zh[1]["steps"]==list(path) and
                  all(q[0]["text"].startswith(parent["text"][q[0]["language"]]) for q in (zh,en)),
                  "Historical parent or language changed")
            dates.add(str(d))
            text.update(json.dumps([zh,en],ensure_ascii=False,sort_keys=True).encode())
            examples.setdefault(start,dict(day=str(d),params=args[1],zh=zh[0]["text"],en=en[0]["text"]))
    check((len(dates),len(examples))=={loss.HOURS:(28,5),loss.NEXT:(25,4),peak.TOOL:(18,3)}[goal],
          "Maturity mismatch")
    return dict(steps=list(path),example_object=loss.SCOPE,examples=examples,
                bilingual_days=len(dates),wording_sha256=text.hexdigest())


def build():
    base = read(previous.OUT)
    check(base==previous.build() and base["count"]==50101 and set(base["paths"])==set(w.prior.PATHS),
          "Earlier release")
    files = [previous.OUT,RESULTS/"briefing_distribution.json",RESULTS/"revisit_observations.json",
             HERE/"workflows.py",HERE/"catalog.py",HERE/"observations.py",
             loss.OUT/"manifest.json",peak.OUT/"manifest.json"]
    hosts = read(files[1])["index"]["files"]
    check(set(hosts)=={"gpu04","gpu05"} and all(x["results/briefing_catalog.json"]==
          [files[0].stat().st_size,digest(files[0])] for x in hosts.values()),"Release receipt")
    observed = observations.check()
    decline = loss.verify()
    windows = peak.verify()["windows"]
    rows = [r for item in windows for r in item["tools"][peak.TOOL]["rows"]]
    paired = [r for r in rows if r[10] is not None]
    comparison = dict(positions=len(rows),distinct_ids=len({r[1] for r in rows}),complete=len(paired),
                      lower_majority_up=sum(r[10]<0 and r[12]>=4 for r in paired),
                      higher_minority_up=sum(r[10]>0 and r[12]<4 for r in paired))
    registry = base["paths"].copy()
    follow = {k:list(v) for k,v in base["followups"].items()}
    for goal,path in w.NEW.items():
        registry[goal] = describe(goal,path)
        follow.setdefault(path[0],[]).append(goal)
    check(set(registry)==set(w.PATHS) and sum(map(len,follow.values()))==26 and
          set((HERE/"sql").glob("*.sql"))=={*loss.SQL.values(),peak.SQL},"Path or SQL inventory")
    return dict(count=base["count"],inputs={p.relative_to(ROOT).as_posix():digest(p) for p in files},
                paths=registry,new_goals=list(w.NEW),followups=follow,followup_goals=sum(map(len,follow.values())),
                original_business_sql=base["original_business_sql"],business_sql=base["business_sql"]+len(w.NEW),
                second_week=comparison,hourly=decline["hourly"],recovery=decline["recovery"],
                periodic=observed["periodic"]["all"],cache_measured=False,new_requests=0,reports_generated=False,
                note="Historical comparisons only. The original rank, not a later ranking, supplies the IDs.")


if __name__=="__main__":
    report = build()
    check(report["business_sql"]==105 and report["original_business_sql"]==74,"SQL count")
    write(OUT,report)
    print(report["business_sql"],report["followup_goals"],report["second_week"])
