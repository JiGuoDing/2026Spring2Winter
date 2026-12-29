"""Read-only verification of the merged stream, trigger history and the actual two-step calls."""
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime
from hashlib import sha256
import gzip
import json

from linked30 import plan
from linked30.plan import HISTORY, ROOT, BASE, PIN, build, require, read, digest
from linked30.execute import implementation
from linked30.publish import NAMES, stripped, audit_stats, count
import stability29
import stability29_steps


def raw_rows(folder):
    with ExitStack() as stack:
        yield from zip(*(stack.enter_context(gzip.open(folder/k)) for k in NAMES), strict=True)


def subjects(parent, rows):
    """Identity of a business subject, separate from a SQL/cache key or the direction of change."""
    if parent=="repeat_leaders":
        return {row[0] for row in rows}
    if parent in ("rolling/edit_clusters","extended/unmatched_runs","filings/current_share"):
        return {tuple(r[:3]) for r in rows}
    if parent=="filings/period_coverage":
        return {r[0] for r in rows}
    require(parent in ("rolling/edit_neighbors","filings/publication_batches",
                       "filings/ranked_evidence","filings/question_versions"),"unknown subject")
    return {tuple(r[:2]) for r in rows}


def current(parent, t):
    if len(t["steps"])<2:
        return set()
    rows = t["steps"][0]["rows"]
    if parent=="filings/question_versions":
        rows = [r for r in rows if r[2] or not r[3]]
    elif parent=="filings/period_coverage":
        rows = [r for r in rows if r[2] or min(r[3:])<r[1]]
    return subjects(parent, rows)


def exposure(table, parent, previous, trace):
    """Separate missing authorization, no new detail, and changed comparison lists."""
    table["requests"] += 1
    if trace["status"]=="denied":
        table["denied"]+=1
        return
    by_now = current(parent,trace)
    old = subjects(parent,previous)
    require(old, "no triggering subject")
    overlap = by_now & old
    table["authorized"] += 1
    table["newly_observed_subjects"] += len(old)
    table["original_subjects_detailed"] += len(overlap)
    table["some_original_detailed"] += bool(overlap)
    table["every_original_detailed"] += (old == overlap)
    table["different_list_only"] += bool(by_now and not overlap)
    table["no_detail"] += not by_now


def audit(root=ROOT):
    old = plan.base()
    document = read(root/"summary.json")
    signed = digest(root/"summary.json")
    require(document["previous_sha256"]==PIN and document["previous_version"]==BASE.name, "prior version")
    for folder, entries in ((root,document["files"]),(HISTORY,document["code"]),(HISTORY,document["inputs"])):
        for key,h in entries.items():
            p = folder/key
            require(p.resolve().is_relative_to(folder.resolve()) and digest(p)==h, "file changed: "+key)
    require(all(document["files"][name]==sha for name,sha in old["files"].items() if name not in NAMES),
            "original roles, release levels or cases changed")
    require(read(root/"linked_policy.json")==plan.SETTINGS, "changed policy")
    proof = read(root/"linked_execution.json")
    require(proof["schedule"]["hashes"]["cases.jsonl.gz"]==document["files"]["linked_cases.jsonl.gz"],
            "changed case records")
    rules = [(a,b,datetime.fromisoformat(lo),datetime.fromisoformat(hi)) for a,b,lo,hi in plan.w.RULES]
    members = stability29.cohorts(read(root/"users.json"),document["waves"])
    timeline = sha256()
    business = sha256()
    issued = sha256()
    ids = set()
    people = defaultdict(set)
    totals = defaultdict(audit_stats)
    states = defaultdict(Counter)
    coverage = defaultdict(Counter)
    linked = {}
    problems = defaultdict(set)
    def history():
        previous = None
        originals = raw_rows(BASE)
        with gzip.open(root/"linked_cases.jsonl.gz") as ch:
            for raw in raw_rows(root):
                a,b,t = map(json.loads, raw)
                r = a | b
                pos = r["at"], r["id"]
                require((previous is None or previous < pos) and r["id"] not in ids and
                        a.keys() == set(build.PUBLIC) and a.keys() & b.keys() == {"id"} and
                        a["id"]==b["id"]==t["id"] and r["at"]==t["at"] and r["user"] in members and
                        r["user"].startswith(r["tenant"]+"-"), "ID, clock, user, or order")
                previous = pos
                ids.add(r["id"])
                category = "linked" if r["action"]=="linked_review" else "previous"
                for k in ("combined",category):
                    people[k].add(r["user"])
                    count(totals[k],r,t)
                timeline.update(raw[0])
                timeline.update(raw[1])
                business.update(build.encode(stripped(t)))
                if category=="linked":
                    require(r["source_request"] in linked and r["parent"] is None, "orphaned assignment")
                    source, fresh = linked.pop(r["source_request"])
                    require(source["at"] < r["at"] and source["intent"] == r["steps"][0] and
                            all(source[k]==r[k] for k in ("tenant","scope","user","object","params","language")),
                            "wrong mandate or audience")
                    issued.update(build.encode(r))
                    require(implementation(r["scope"]).verify(r,t), "independent result mismatch")
                    x = stability29.item(r,t,members[r["user"]],rules,{})
                    when = datetime.fromisoformat(x.at[:-1])
                    grants = [(lo.isoformat(),hi.isoformat()) for u,d,lo,hi in rules
                              if u==x.tenant and d==x.domain and lo<=when<hi]
                    stability29_steps.signatures(x,t["steps"],grants)
                    states[r["intent"]][t["derived"]["follow_up"]] += 1
                    exposure(coverage[r["intent"]],r["steps"][0],fresh,t)
                else:
                    require(next(originals,None)==raw, "prior record not byte-identical")
                    if r["intent"] not in plan.PATHS:
                        continue
                    case = json.loads(ch.readline())
                    require(case["source"]==r["id"], "case misalignment")
                    if "fresh" in case:
                        key = (r["tenant"],r["user"],r["intent"],r["object"])
                        observed = plan.issues(r["intent"],t["steps"][0])
                        fresh = [k for k in observed if k not in problems[key]]
                        problems[key].update(observed)
                        require(len(fresh)==case["fresh"] and
                                sha256(build.encode(fresh)).hexdigest()==case["subject_sha256"],"issue set changed")
                        if case["state"]=="issued":
                            linked[r["id"]] = r,fresh
                    yield r,t
            require(next(originals,None) is None and ch.readline()==b"" and not linked, "omitted history")

    requests,cases = plan.plan(history(),plan.assignments())
    require(issued.digest()==sha256(b"".join(map(build.encode,requests))).digest(), "trigger replay mismatch")
    with gzip.open(root/"linked_cases.jsonl.gz") as decisions:
        for case,line in zip(cases,decisions,strict=True):
            require(build.encode(case)==line,"decision drift")
    require(Counter(c["state"] for c in cases)==document["linked_decisions"] and
            states==document["linked_outcomes"],"decision totals")
    for k,v in totals.items():
        v.update(users=len(people[k]),distinct_sql=len(v["by_tool"]))
    require(build.encode(totals)==build.encode(document["counts"]) and
            totals["previous"]==old["counts"]["combined"] and people["combined"]==members.keys(),"wrong counts")
    require(timeline.hexdigest()==document["lineage_sha256"] and
            business.hexdigest()==document["business_sha256"] and digest(root/"summary.json")==signed,
            "changed order or receipts")
    return dict(summary_sha256=signed,parent_sha256=PIN,requests=len(ids),users=len(people["combined"]),
                original=totals["previous"]["requests"],added_linked=len(requests),
                sql_calls=totals["combined"]["sql_calls"],added_sql_calls=totals["linked"]["sql_calls"],
                ordered_prior_bytes=True,full_trigger_replay=True,independent_results=True,
                cases=len(cases),lineage_sha256=timeline.hexdigest(),business_sha256=business.hexdigest(),
                subject_coverage=coverage)


if __name__=="__main__":
    print(json.dumps(audit(), indent=2))
