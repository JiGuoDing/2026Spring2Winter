"""Match six sets of business-contract checks to one unmodified request stream.

Run python -B -m relations.catalog [--write]. No new workload or cache replay.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import gzip
from hashlib import sha256
import json
from pathlib import Path

from continuity.reports import FROZEN, MANIFEST_SHA256, SUMMARY_SHA256
from expanded.wiki import _digest, _require
from relations import workflows as w

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT/"results/relations_catalog.json"
AUDITS = [prefix+"_"+domain for prefix in ("continuity","affinity","relations")
          for domain in ("pages","reports")]


def signed(p, inputs, expected=None):
    digest = sha256(p.read_bytes()).hexdigest()
    key = p.relative_to(ROOT).as_posix()
    _require(inputs.setdefault(key,digest)==digest and (expected is None or digest==expected),
             "Unexpected evidence digest: "+key)
    return p


def records(inputs):
    rows = {}
    for name in AUDITS:
        folder = ROOT/"results"/name
        manifest = json.loads(signed(folder/"manifest.json",inputs).read_bytes())
        files = manifest.get("files",manifest)
        for filename,entry in files.items():
            digest = entry if isinstance(entry,str) else entry["sha256"]
            signed(folder/filename,inputs,digest)
        _require("checks.jsonl.gz" in files,"Missing verification records")
        with gzip.open(folder/"checks.jsonl.gz") as f:
            for line in f:
                check = json.loads(line)
                n = check["v5_row"]
                _require(n not in rows and check["detail"] in w.PATHS and
                         (check["parent"],check["detail"])==w.PATHS[check["detail"]],
                         "Duplicate request or unregistered path")
                rows[n] = name,check
    return rows


def match(r,b,t,position,proof):
    name,check = proof
    child = check["detail"]
    parent = b["intent"]
    _require(check["id"]==r["id"]==t["id"] and t["at"]==r["at"] and position==check["v5_row"]
             and b["steps"]==[parent]==[check["parent"]] and len(t["steps"])==1
             and check.get("action",b["action"])==b["action"],"Wrong original context")
    step = t["steps"][0]
    _require(step["verified"] is True and step["tool"]==parent and t["status"]==step["status"]
             and step.get("reference_sha256")==check["parent_sha256"],"Parent result drift")
    if b["scope"]=="wiki":
        expected_action = "resend" if name=="resend_pages" else "independent"
        _require(name.endswith("_pages") and b["action"]==expected_action
                 and check["scope"]==step["scope"]==b["object"]
                 and check["scope_sha256"]==step["scope_sha256"]
                 and check["snapshot"]==step["snapshot"] and check["bounds"]==step["bindings"],
                 "Page list, bounds or clock changed")
    else:
        _require(name.endswith("_reports") and check["verified"] is True,"Unverified filing audit")
    size = check.get("detail_rows",check.get("rows"))
    if t["status"]=="denied":
        _require(check["status"]=="denied" and not size and not check["detail_sha256"],"Data after denial")
        return "denied"
    _require(step.get("scope",step.get("portfolio"))==b["object"], "Scope drift")
    if check["status"] in {"verified","ok"}:
        _require(size>0 and t["status"]=="ok" and check["detail_sha256"],"Missing detail")
        return "executed"
    reason = "empty_parent" if t["status"]=="empty" else "no_selected_keys"
    expected = "skipped" if b["scope"]=="filings" else (
        "empty_parent_skipped" if reason=="empty_parent" else reason)
    _require(check["status"]==expected and size==0,"Unexpected skip")
    return reason


def resends(source):
    """The page audits covered independent questions. Check all original resends too."""
    groups = defaultdict(list)
    with gzip.open(source[0]) as queries,gzip.open(source[1]) as bindings,gzip.open(source[2]) as trace:
        for i,(x,y,z) in enumerate(zip(queries,bindings,trace,strict=True),1):
            b = json.loads(y)
            parent = b["intent"]
            if (b["scope"]!="wiki" or b["action"]!="resend" or parent not in w.BY_PARENT
                    or b["steps"]!=[parent]):
                continue
            r,t = json.loads(x),json.loads(z)
            child = w.BY_PARENT[parent]
            w.prepare(child,b["object"],b["params"],r["at"],r["tenant"])
            _require(t["id"]==b["id"]==r["id"] and t["at"]==r["at"]
                     and len(t["steps"])==1,"Misaligned resend")
            module = w.pages if child in w.pages.TOOLS else w.prior.PAGE_TOOLS[child][0]
            groups[module,b["object"]].append((i,r,b,t["steps"][0]))
    proofs,inputs = {},{}
    for (module,scope),group in groups.items():
        if module not in inputs:
            inputs[module] = module.Inputs()
        with closing(module.Backend(inputs[module],scope)) as backend:
            for i,r,b,step in group:
                out = backend.execute(b["intent"],b["params"],r["at"],r["tenant"],step)
                rows,values,args = (out.pop(k) for k in ("rows","values","bindings"))
                _require(rows==step["rows"] and out["sql_calls"]==1+bool(args),"Resend drift")
                out.update(v5_row=i,id=r["id"],action="resend",parent_sha256=_digest(rows),
                           ordered_bindings_sha256=_digest(args),detail_rows=len(values),
                           detail_sha256=_digest(values))
                proofs[i] = out
    _require(len(proofs)==56,"Incomplete page resends")
    return proofs


def build():
    inputs = {}
    for p in [Path(__file__).resolve(),ROOT/"relations/workflows.py",ROOT/"affinity/workflows.py",
              ROOT/"results/policy_distribution.json",ROOT/"results/filing_business_v1.json"]:
        signed(p,inputs)
    for folder in ("affinity","continuity","relations"):
        for p in [ROOT/folder/"pages.py",ROOT/folder/"reports.py",*sorted((ROOT/folder/"sql").glob("*.sql"))]:
            signed(p,inputs)
    manifest = json.loads(signed(FROZEN/"manifest.json",inputs,MANIFEST_SHA256).read_bytes())
    audit = json.loads(signed(FROZEN/"dual/summary.json",inputs,SUMMARY_SHA256).read_bytes())
    _require(audit["manifest_sha256"]==MANIFEST_SHA256 and audit["verified"]==manifest["count"]==50101,
             "Unexpected request release")
    paths = {c:dict(parent=p,child=c,actions=Counter(),authorized=0,contract_checks=Counter(),
                   wording_sha256=sha256(),distinct_outputs=set(),by_action=defaultdict(Counter))
             for p,c in w.PATHS.values()}
    checks = records(inputs)
    counts = Counter()
    order = ("","")
    source = [signed(FROZEN/k,inputs,manifest["files"][k]) for k in ("requests.jsonl.gz","bindings.jsonl.gz")]
    source.append(signed(FROZEN/"dual/trace.jsonl.gz",inputs,audit["trace_sha256"]))
    extra = resends(source)
    _require(checks.keys().isdisjoint(extra),"Repeated verification context")
    checks.update({pos:("resend_pages",record) for pos,record in extra.items()})
    with gzip.open(source[0]) as queries,gzip.open(source[1]) as bindings,gzip.open(source[2]) as trace:
        for i,(x,y,z) in enumerate(zip(queries,bindings,trace,strict=True),1):
            r,b = json.loads(x),json.loads(y)
            _require(r["id"]==b["id"] and order<(r["at"],r["id"]),"Out-of-order request")
            order = r["at"],r["id"]
            child = w.BY_PARENT.get(b["intent"])
            if not child or b["steps"]!=[b["intent"]]:
                _require(i not in checks,"Follow-up added to an unrelated workflow")
                continue
            entry = paths[child]
            entry["actions"][b["action"]]+=1
            counts["parent_contexts"]+=1
            # A business goal has already been declared. Compile its wording
            # before reading the historical result, even when that result is empty.
            try:
                for language in ("zh","en"):
                    question,route = w.request(child,b["object"],b["params"],r["at"],r["tenant"],language)
                    _require(route["steps"]==b["steps"]+[child] and
                             all(route[k]==b[k] for k in ("scope","object","mode","params")) and
                             question["text"] and question["text"]!=r["text"], "Wording or slot mismatch")
                    wire = json.dumps([r["id"],question,route],sort_keys=True,ensure_ascii=False)
                    entry["wording_sha256"].update((wire+"\n").encode())
                entry["authorized"]+=1
                allowed = True
            except PermissionError:
                allowed = False
            t = json.loads(z)
            _require(t["id"]==r["id"] and allowed==(t["status"]!="denied"),"Changed authorization")
            _require(i in checks,"Missing contract audit")
            proof = checks.pop(i)
            status = match(r,b,t,i,proof)
            entry["contract_checks"][status]+=1
            entry["by_action"][b["action"]][status]+=1
            counts[status]+=1
            if status=="executed":
                entry["distinct_outputs"].add(proof[1]["detail_sha256"])
    _require(i==50101 and not checks and all(e["contract_checks"]["executed"] for e in paths.values()),
             "Incomplete coverage")
    for entry in paths.values():
        entry["distinct_outputs"] = len(entry["distinct_outputs"])
        entry["wording_sha256"] = entry["wording_sha256"].hexdigest()
    _require(counts["parent_contexts"]==sum(counts.values())-counts["parent_contexts"],"Count mismatch")
    return dict(inputs=inputs,count=i,paths=paths,summary=counts,
                contract_scope="All standalone parent contexts in both domains, including skips and denials.",
                wiki_resend_checks=[extra[k] for k in sorted(extra)],
                wording_scope="Both languages for authorized parent contexts. Not inserted into traffic.",
                new_requests=0,cache_measured=False)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    data = build()
    blob = (json.dumps(data,indent=2,ensure_ascii=False,sort_keys=True)+"\n").encode()
    if args.write and not OUTPUT.exists():
        with OUTPUT.open("xb") as f:
            f.write(blob)
    if OUTPUT.exists():
        _require(OUTPUT.read_bytes()==blob,"Catalog differs from existing release")
    print(data["summary"])
