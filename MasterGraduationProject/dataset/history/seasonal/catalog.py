"""Check the new goals without reassigning them to historical requests."""
from hashlib import sha256
import json
from longscan import catalog as previous
from longscan.site_run import DAYS,RESULTS,ROOT,digest
from longscan.web import read,write,check
from seasonal import workflows as w
from seasonal.peak_run import HERE

OUT = RESULTS/"seasonal_catalog.json"


def build():
    prior = read(previous.OUT)
    check(prior==previous.build() and prior["count"]==50101 and set(prior["paths"])==set(w.prior.PATHS),
          "Earlier workload drift")
    files = [previous.OUT,RESULTS/"longscan_distribution.json",HERE/"workflows.py",HERE/"catalog.py"]
    host_files = read(files[1])["index"]["files"]
    check(set(host_files)=={"gpu04","gpu05"} and all(items["results/longscan_catalog.json"]==
          [previous.OUT.stat().st_size,digest(previous.OUT)] for items in host_files.values()),"Earlier release")
    for m in (w.peaks,w.weekdays,w.edits):
        proof = m.OUT/"manifest.json"
        files.append(proof)
        pins = read(proof)
        for kind,base in (("inputs",ROOT),("files",proof.parent)):
            for name,d in pins[kind].items():
                check(digest(base/name)==d,"Changed proof: "+name)
        expected = m.verify()
        if m is not w.edits:
            check(expected==read(m.OUT/"report.json"),"Different report")
    catalog = prior["paths"].copy()
    children = {k:list(v) for k,v in prior["followups"].items()}
    for goal,seq in w.NEW.items():
        m = w.service(goal)
        choices = [dict(months=n) for n in w.edits.MONTHS] if m is w.edits else [{}]
        words = sha256()
        examples = []
        for params in choices:
            for day in DAYS:
                args = goal,m.SCOPE,params,f"{day}T00:00:00Z","alpha"
                zh,en = [w.request(*args,language=lang) for lang in ("zh","en")]
                check(zh[1]==en[1] and zh[1]["steps"]==list(seq),"Inconsistent language")
                words.update(json.dumps([zh,en],sort_keys=True,ensure_ascii=False).encode())
                if day==DAYS[0]:
                    examples.append(dict(params=params,zh=zh[0]["text"],en=en[0]["text"]))
        if len(seq)==2:
            children.setdefault(seq[0],[]).append(goal)
        catalog[goal] = dict(steps=list(seq),example_object=m.SCOPE,first_day_examples=examples,
                             bilingual_days=len(DAYS),wording_sha256=words.hexdigest())
    check({p.stem for p in (HERE/"sql").glob("*.sql")}==set(w.NEW),"SQL inventory")
    check(set(catalog)==set(w.PATHS) and sum(map(len,children.values()))==20,"Workflow inventory")
    return dict(count=prior["count"],inputs={f.relative_to(ROOT).as_posix():digest(f) for f in files},
                original_business_sql=prior["original_business_sql"],business_sql=prior["business_sql"]+len(w.NEW),
                new_goals=list(w.NEW),paths=catalog,followups=children,followup_goals=sum(map(len,children.values())),
                single_new_goals=sum(len(s)==1 for s in w.NEW.values()),new_requests=0,cache_measured=False,
                note="One existing workload. New validated queries do not assign new intents to existing requests.")


if __name__=="__main__":
    report = build()
    check(report["business_sql"]==98 and report["original_business_sql"]==74,"SQL total")
    write(OUT,report)
    print(report["business_sql"],report["followup_goals"],report["count"])
