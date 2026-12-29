"""Audit optional business goals against the unchanged development release."""
from collections import defaultdict
import json
from hashlib import sha256

from longscan import workflows as w
from longscan.web import check,read,write,verify
from longscan.site_run import DAYS,HERE,ROOT,RESULTS,digest
from continuity.reports import FROZEN,MANIFEST_SHA256,SUMMARY_SHA256

OUT = RESULTS/"longscan_catalog.json"


def build():
    files = [FROZEN/"manifest.json",FROZEN/"dual/summary.json",RESULTS/"relations_catalog.json",
             RESULTS/"relations_distribution.json",HERE/"workflows.py",HERE/"catalog.py"]
    check(digest(files[0])==MANIFEST_SHA256 and digest(files[1])==SUMMARY_SHA256,"Trace mismatch")
    existing = read(files[2])
    check(existing["count"]==read(files[0])["count"]==read(files[1])["verified"]==50101 and
          set(existing["paths"])==set(w.prior.PATHS),"Lost original context")
    for host,inventory in read(files[3])["index"]["files"].items():
        check(inventory["results/relations_catalog.json"]==[files[2].stat().st_size,digest(files[2])],
              "Earlier receipt drift: "+host)
    for name in ("web","trend","reports"):
        path = RESULTS/("longscan_"+name)/"manifest.json"
        manifest = read(path)
        files.append(path)
        for kind,base in (("inputs",ROOT),("files",path.parent)):
            for rel,record in manifest[kind].items():
                expected = record if isinstance(record,str) else record["sha256"]
                check(digest(base/rel)==expected,"Input drift: "+rel)
    wk = verify()
    check(wk==read(RESULTS/"longscan_web/report.json"),"Web summary")
    tr = read(RESULTS/"longscan_trend/report.json")
    fa = read(RESULTS/"longscan_reports/audit.json")
    result = fa["results"][w.reports.COMPARATIVE]
    check(tr["days"]==28 and tr["sql_calls"]==56 and result["mismatches"]==0 and
          result["requests"]==result["verified_sql"]+result["denied"]==2089,"Incomplete domain proof")
    registry = {name:dict(steps=list(seq)) for name,seq in w.PATHS.items()}
    children = defaultdict(list)
    for name,seq in w.PATHS.items():
        if len(seq)>1:
            children[seq[0]].append(name)
    for goal in w.NEW:
        if goal in w.web.COLUMNS:
            obj,slots = w.web.SCOPE,{}
        elif goal in w.trend.TOOLS:
            obj,slots = w.trend.SCOPE,dict(k=20)
        else:
            obj,slots = "all",{}
        words = sha256()
        samples = {}
        for day in DAYS:
            at = f"{day}T00:00:00Z"
            zh,en = [w.request(goal,obj,slots,at,"alpha",lang) for lang in ("zh","en")]
            check(zh[1]==en[1] and zh[1]["steps"]==list(w.PATHS[goal]),"Different language paths")
            words.update(json.dumps([zh,en],sort_keys=True,ensure_ascii=False).encode())
            if day==DAYS[0]:
                samples = dict(zh=zh[0]["text"],en=en[0]["text"])
        registry[goal].update(example_object=obj,example_params=slots,first_day_examples=samples,
                              bilingual_days=len(DAYS),wording_sha256=words.hexdigest())
    return dict(inputs={p.relative_to(ROOT).as_posix():digest(p) for p in files},
                count=existing["count"],paths=registry,followups=dict(children),new_goals=list(w.NEW),
                original_business_sql=len(read(files[1])["calls_by_script"]),
                business_sql=len(read(files[1])["calls_by_script"])+len(w.PATHS),
                single_new_goals=sum(len(s)==1 for s in w.NEW.values()),
                followup_goals=sum(map(len,children.values())),
                new_requests=0,cache_measured=False,
                note="One workload. Business coverage checks are not new traffic or measured reuse.")


if __name__=="__main__":
    report = build()
    check(report["business_sql"]==93 and report["followup_goals"]==17,"Inventory")
    write(OUT,report)
    print(report["count"],report["business_sql"],report["followup_goals"])
