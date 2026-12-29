"""Validate optional continuation paths against the immutable v5 trace and v14 catalog."""
from collections import Counter
from datetime import date, timedelta
import gzip
from hashlib import sha256
import json
from pathlib import Path

from business.filings.reference import signature
from chain.distribute import _check_receipts
from continuation import workflows as w
from continuity.reports import FROZEN, MANIFEST_SHA256, SUMMARY_SHA256
from expanded.wiki import _require as check
from seasonal.peak_run import ROOT, RESULTS, digest, read, write

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"continuation_catalog.json"
PRIOR = RESULTS/"duties_catalog.json"
UPSTREAM = RESULTS/"duties_distribution.json"
TRACE = FROZEN/"dual/trace.jsonl.gz"
REPORTS = {w.wiki:RESULTS/"continuation_wiki", w.finance:RESULTS/"continuation_finance"}
PINS = {PRIOR:"4ec029ef321dfa89035b003e2ab72f0aa99a675a86a605f117869412cea69bed",
        UPSTREAM:"8c79a255a4ebc41df294f930a45066fd08dfb5ec2c5531f70546c2b0754d9f93",
        FROZEN/"manifest.json":MANIFEST_SHA256, FROZEN/"dual/summary.json":SUMMARY_SHA256}


def inherited():
    check(all(digest(p)==h for p,h in PINS.items()),"Earlier catalog or stream receipt drift")
    base,release = read(PRIOR),read(UPSTREAM)
    index = release["index"]
    _check_receipts(index,release["receipts"])
    check(index["version"]==14 and set(index["files"])=={"gpu04","gpu05"},"Prior release")
    for files in index["files"].values():
        check(files["results/duties_catalog.json"]==[PRIOR.stat().st_size,digest(PRIOR)],"Earlier catalog")
        for filename,(size,h) in files.items():
            path = ROOT/filename
            check(path.resolve()==path and ROOT in path.parents and path.stat().st_size==size
                  and digest(path)==h,"Earlier release input: "+filename)
    check(base["business_sql"]==109 and base["original_business_sql"]==74 and base["count"]==50101 and
          {k:tuple(v["steps"]) for k,v in base["paths"].items()}==w.prior.PATHS,"Registry drift")
    trace = read(FROZEN/"dual/summary.json")
    names = set(trace["calls_by_script"])
    check(len(names)==74 and names.isdisjoint(w.PATHS) and
          {m.PARENT for m in REPORTS}<=names and trace["manifest_sha256"]==MANIFEST_SHA256,
          "Invalid script accounting or new parent")
    return base,trace["trace_sha256"]


def evidence(module,trace_hash):
    directory = REPORTS[module]
    report = read(directory/"summary.json")
    proof = directory/"checks.jsonl.gz"
    check(report["source_requests"]==50101 and report["source_manifest_sha256"]==MANIFEST_SHA256 and
          report["trace_sha256"]==trace_hash and report["parent"]==module.PARENT and
          report["tool"]==module.TOOL and report["sql_sha256"]==module.SQL_HASHES[module.TOOL] and
          report["columns"]==module.COLUMNS[module.TOOL] and report["types"]==module.TYPES[module.TOOL],
          "Query signature or provenance")
    expected = (module.PATH, module.PATH.with_name("__init__.py"), module.PATH.with_name("__main__.py"))
    check(report["code"]=={p.name:digest(p) for p in expected} and
          report["files"]=={proof.name:digest(proof)},"Continuation code or result drift")
    raw = gzip.decompress(proof.read_bytes())
    rows = [json.loads(line) for line in raw.splitlines()]
    h = signature(rows) if module is w.finance else sha256(raw).hexdigest()
    check(h==report["output_sha256"] and
          len(rows)==len({r["id"] for r in rows})==len({r["v5_row"] for r in rows})==report["covered"],
          "Duplicate or altered follow-up")
    outcomes = Counter(value[-1] for r in rows for value in r["rows"])
    check(outcomes==report["outcomes"] and sum(outcomes.values())==report["returned_rows"] and
          len({r["at"][:10] for r in rows})==len(report["days"]),"Composition changed")
    return report,rows


def original_rows(wanted,trace_hash):
    manifest = read(FROZEN/"manifest.json")
    paths = (FROZEN/"requests.jsonl.gz", FROZEN/"bindings.jsonl.gz", TRACE)
    check(all(digest(p)==manifest["files"][p.name] for p in paths[:2]) and digest(TRACE)==trace_hash,
          "Original stream changed")
    records = {}
    with gzip.open(paths[0]) as rq, gzip.open(paths[1]) as bk, gzip.open(paths[2]) as tr:
        for n,triple in enumerate(zip(rq,bk,tr,strict=True),1):
            if n not in wanted:
                continue
            public,binding,receipt = map(json.loads,triple)
            check(public["id"]==binding["id"]==receipt["id"] and public["at"]==receipt["at"],
                  "Original alignment")
            records[n] = public,binding,receipt["steps"][0]
    check(records.keys()==wanted and n==manifest["count"]==50101,"Incomplete original input")
    return records,paths


def describe(module,report,rows,records):
    goal = module.TOOL
    words = sha256()
    example = None
    accepted = 0
    for row in rows:
        pub,b,receipt = records[row["v5_row"]]
        scope,params,at,tenant = b["object"],b["params"],pub["at"],pub["tenant"]
        check(row["id"]==pub["id"] and row["at"]==at and row["tenant"]==tenant and
              b["steps"][0]==receipt["tool"]==module.PARENT and receipt["verified"] and
              row["snapshot"]==receipt["snapshot"],"Wrong original request or date")
        if module is w.wiki:
            old,route,prior = records[row["previous_row"]]
            check(row["previous_id"]==old["id"] and old["user"]==pub["user"] and old["tenant"]==tenant
                  and date.fromisoformat(at[:10])-date.fromisoformat(old["at"][:10])==timedelta(days=1)
                  and route["object"]==row["scope"]==scope and route["params"]==row["params"]==params
                  and route["action"]==b["action"]=="periodic" and prior["verified"]
                  and prior["tool"]==module.PARENT and row["source_snapshot"]==prior["snapshot"]
                  and row["current_rows_sha256"]==receipt["reference_sha256"],"Invalid subscription pair")
            keys = [[i,x[0],x[3]] for i,x in enumerate(prior["rows"],1)]
        else:
            prior = receipt
            check(row["params"]==dict(params,portfolio=scope) and row["parent_status"]==prior["status"],
                  "Different reporting scope")
            keys = [[i,*x[:2]] for i,x in enumerate(prior["rows"],1)]
        check(row["parent_rows_sha256"]==prior.get("reference_sha256") and
              [x[:3] for x in row["rows"]]==keys,"Changed rank or membership")
        if prior["status"]=="denied":
            check(not row["rows"] and not row["reference_sha256"],"Unauthorized disclosure")
            try:
                w.prepare(goal,scope,params,at,tenant)
            except PermissionError:
                continue
            raise ValueError("Denied request admitted by new route")
        check(prior["status"]=="ok" and row["rows"] and signature(row["rows"])==row["reference_sha256"],
              "Unverified result or altered order")
        args = goal,scope,params,at,tenant
        zh,en = [w.request(*args,lang) for lang in ("zh","en")]
        check(zh[1]==en[1] and zh[1]["steps"]==list(w.NEW[goal]) and zh[1]["params"]==params
              and zh[1]["object"]==scope and zh[1]["scope"]==b["scope"],"Different language route")
        accepted+=1
        words.update(json.dumps([zh,en],sort_keys=True,ensure_ascii=False).encode())
        if example is None:
            example = dict(at=at,tenant=tenant,scope=scope,params=params,zh=zh[0]["text"],en=en[0]["text"])
    check(accepted==report["verified_continuations"] and example,"Coverage mismatch")
    return dict(steps=list(w.NEW[goal]),example=example,wording_sha256=words.hexdigest(),
                checked_contexts=len(rows),verified_continuations=accepted,
                snapshot_rule="previous_and_current_utc_midnight" if module is w.wiki else "same_arrival",
                parent_status=report["parent_status"],outcomes=report["outcomes"])


def build():
    base,trace_hash = inherited()
    files = [*PINS,HERE/"workflows.py",HERE/"catalog.py"]
    audits = {m:evidence(m,trace_hash) for m in REPORTS}
    wanted = {r[k] for _,rows in audits.values() for r in rows for k in ("v5_row","previous_row") if k in r}
    records,paths = original_rows(wanted,trace_hash)
    files.extend(paths)
    registry = base["paths"].copy()
    follow = {k:list(v) for k,v in base["followups"].items()}
    for module,(report,rows) in audits.items():
        folder = REPORTS[module]
        files.extend((folder/"summary.json",folder/"checks.jsonl.gz"))
        files.extend(module.PATH.with_name(f) for f in report["code"])
        registry[module.TOOL] = describe(module,report,rows,records)
        follow.setdefault(module.PARENT,[]).append(module.TOOL)
    check(set(HERE.rglob("*.sql"))=={m.PATH for m in REPORTS} and set(registry)==set(w.PATHS) and
          sum(map(len,follow.values()))==32 and len(registry)+base["original_business_sql"]==111,
          "SQL inventory or registration")
    return dict(count=base["count"],inputs={p.relative_to(ROOT).as_posix():digest(p) for p in files},
                paths=registry,new_goals=list(w.NEW),followups=follow,followup_goals=32,
                original_business_sql=base["original_business_sql"],business_sql=base["business_sql"]+len(w.NEW),
                new_requests=0,cache_measured=False,reports_generated=False,
                note="Optional queries on existing contexts. No new user traffic or observed follow-up frequency.")


def release_index():
    """Prepare the two inventories locally. No network access or publication."""
    check(read(OUT)==build(),"Continuation catalog changed")
    common = {OUT,UPSTREAM,HERE/"workflows.py",HERE/"catalog.py",HERE/"test_workflows.py",HERE/"README.md"}
    hosts = {"gpu04":w.wiki,"gpu05":w.finance}
    for module,folder in REPORTS.items():
        summary = read(folder/"summary.json")
        common.add(folder/"summary.json")
        common.update(module.PATH.with_name(name) for name in summary["code"])
        common.update(module.PATH.with_name(name) for name in ("README.md","test_"+module.PATH.parent.name+".py"))
    check({p for p in HERE.rglob("*") if p.is_file() and p.suffix in (".py",".sql",".md")}==common-{p for p in common if RESULTS in p.parents},
          "Incomplete release sources")
    result = {}
    for host,module in hosts.items():
        files = common | {REPORTS[module]/"checks.jsonl.gz"}
        check(all(p.resolve()==p and ROOT in p.parents and p.is_file() and p.stat().st_size>0 for p in files),
              "Missing or linked release input")
        result[host] = {p.relative_to(ROOT).as_posix():[p.stat().st_size,digest(p)] for p in sorted(files)}
    return dict(version=15,files=result,
                data="Explicit daily page and annual working-capital ranking continuations on unchanged v5 contexts.")


if __name__=="__main__":
    data = build()
    write(OUT,data)
    print(data["business_sql"],data["followup_goals"],data["count"])
