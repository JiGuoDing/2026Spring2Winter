"""Content-addressed release. Reuse the v1 verified, create-only receiver."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from unified.distribute import send,HOSTS
from expanded.generate import OUT,HERE,HISTORY,first,digest,save,canon,CAT
from expanded.quality import verify,examples
from expanded import observations,requests
from expanded.replay import require

def payload():
    def data(path):
        return json.loads(path.read_bytes())
    manifest=data(OUT/"manifest.json")
    previous=data(first.OUT/"manifest.json")
    dual=data(OUT/"dual/summary.json")
    audit=data(OUT/"quality.json")
    require(dual["ordered_result_sha256"]==audit["ordered_result_sha256"] and audit["verified_both"]==manifest["count"],
            "unverified build")
    r=data(OUT/"requests_audit.json")
    require(r["pairs_sha256"]==digest(OUT/"precedents.jsonl.gz"),"request pair drift")
    for p,h in {**audit["signed_sources"],**dual["code"],**manifest["input_sha256"]}.items():
        require(digest(HISTORY/p)==h,"source drift")
    common=[OUT/f for f in ("manifest.json","policy.json","instructions.json","quality.json","observations.json",
                           "requests_audit.json","wiki_contracts.json")]+[HERE/"README.md"]
    for run in ("dual","local"):
        common.extend([OUT/run/"summary.json",OUT/run/"environment.json"])
    pages=[OUT/f for f in ("requests.jsonl.gz","activity.json","objects.json","users.json")]
    results=[OUT/f for f in ("bindings.jsonl.gz","examples.md","precedents.jsonl.gz","dual/trace.jsonl.gz","local/trace.jsonl.gz")]
    # Archive only explicit, small source files. The two original data stores stay in place.
    sources=[HERE/(name+".py") for name in ("generate language language_pages language_relations language_revisions "
        "observations quality reference remote remote_worker replay requests scopes sec test_language test_reference "
        "test_remote test_sec test_wiki test_workload wiki wiki_audit distribute").split()]
    sources.extend([HERE/"sec_portfolios.json",first.HERE/"distribute.py",first.HERE/"quality.py",
                    HISTORY/"results/filing_source_audit.json",HISTORY/"business/catalog/intents.tsv"])
    for obj in (manifest["input_sha256"],dual["code"],previous["input_sha256"],
                data(first.OUT/"february_dual/summary.json")["code"]):
        sources.extend(HISTORY/x for x in obj)
    sources.extend(HISTORY/"business"/e["sql_file"] for e in CAT.values())
    sources.extend(first.OUT/k for k in [*previous["files"],"manifest.json",
        "february_dual/summary.json","february_dual/environment.json","february_dual/trace.jsonl.gz"])
    groups={"gpu04":common+pages,"gpu05":common+results+sources}
    return {h:{p.relative_to(HISTORY).as_posix():[p.stat().st_size,digest(p)] for p in sorted(set(paths))}
            for h,paths in groups.items()}

def publish(upload=False):
    target=OUT/"distribution.json"
    if upload:
        rows,trace,info=verify()
        examples(rows,trace,info)
        observations.run()
        requests.run()
        index=canon(dict(version=2,data="Development workload with synthetic questions and times. Real historical inputs.",
                         files=payload()))
        if target.exists(): require(index==canon(json.loads(target.read_bytes())["index"]),"new version needed")
        for h in HOSTS: send(h,index,False)
    else:
        index=canon(json.loads(target.read_bytes())["index"])
        require(json.loads(index)["files"]==payload(),"release drift")
    receipts=[send(h,index,True) for h in HOSTS]
    save(target,dict(index=json.loads(index),receipts=receipts))
    return receipts

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--publish",action="store_true")
    print(json.dumps(publish(parser.parse_args().publish),indent=2))
