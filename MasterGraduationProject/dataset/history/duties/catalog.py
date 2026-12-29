"""Verify one new optional business question and the existing subscription statistics."""
import json
from hashlib import sha256
from pathlib import Path
from seasonal.peak_run import DAYS,ROOT,RESULTS,digest,read,write
from seasonal.peak_worker import check
from followup import catalog as previous
from duties import observations,workflows as w
from duties.wiki import peers

HERE=Path(__file__).resolve().parent
OUT=RESULTS/"duties_catalog.json"


def describe():
    dates=set()
    examples={}
    text=sha256()
    for day in DAYS:
        for week in peers.WEEKS:
            if peers.calendar(week)["detail_asof"]>str(day):continue
            args=peers.SCOPE,dict(week_start=week),f"{day}T00:00:00Z","alpha"
            original=w.prepare(peers.RANK,*args)
            zh,en=[w.request(peers.TOOL,*args,lang) for lang in ("zh","en")]
            check(zh[1]==en[1] and zh[1]["steps"]==list(w.NEW[peers.TOOL]) and all(
                 pair[0]["text"].startswith(original["text"][pair[0]["language"]]) for pair in (zh,en)),
                 "Changed parent or parameter")
            dates.add(str(day))
            text.update(json.dumps([zh,en],ensure_ascii=False,sort_keys=True).encode())
            examples.setdefault(week,dict(day=str(day),params=args[1],zh=zh[0]["text"],en=en[0]["text"]))
    check((len(dates),len(examples))==(18,3),"Maturity mismatch")
    return dict(steps=list(w.NEW[peers.TOOL]),example_object=peers.SCOPE,examples=examples,
                bilingual_days=len(dates),wording_sha256=text.hexdigest())


def build():
    base=read(previous.OUT)
    check(base==previous.build() and base["business_sql"]==108 and set(base["paths"])==set(w.prior.PATHS),
          "Changed previous release")
    files=[previous.OUT,RESULTS/"followup_distribution.json",HERE/"catalog.py",HERE/"workflows.py",
           HERE/"observations.py",observations.OUT,peers.OUT/"manifest.json"]
    hosts=read(files[1])["index"]["files"]
    check(set(hosts)=={"gpu04","gpu05"} and all(d["results/followup_catalog.json"]==
          [files[0].stat().st_size,digest(files[0])] for d in hosts.values()),"Receipts")
    stats=observations.check()
    check(stats["requests"]==base["count"]==50101 and stats["overall"]["counts"]["roots"]==4368,
          "Different history")
    peers.verify()
    result=read(peers.OUT/"report.json")
    registry={**base["paths"],peers.TOOL:describe()}
    follow={k:list(v) for k,v in base["followups"].items()}
    follow.setdefault(peers.RANK,[]).append(peers.TOOL)
    check(set(registry)==set(w.PATHS) and sum(map(len,follow.values()))==30 and
          set(HERE.rglob("*.sql"))=={peers.source.SQL},"Unexpected paths or SQL")
    return dict(count=base["count"],inputs={p.relative_to(ROOT).as_posix():digest(p) for p in files},
        paths=registry,new_goals=list(w.NEW),followups=follow,followup_goals=30,
        original_business_sql=base["original_business_sql"],business_sql=base["business_sql"]+1,
        subscription=stats["overall"],peer_comparison=result["totals"],cache_measured=False,
        new_requests=0,reports_generated=False,
        note="Observed request relationships and an optional SQL path. No automatic follow-up, roles or reports.")


if __name__=="__main__":
    report=build()
    if OUT.exists():check(read(OUT)==report,"Catalog drift")
    else:write(OUT,report)
    print(report["business_sql"],report["followup_goals"],report["count"])
