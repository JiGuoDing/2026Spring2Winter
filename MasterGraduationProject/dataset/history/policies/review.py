"""Reconcile real decisions, exact results, relevant provenance and paired costs."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import fmean
from cachebench.core import pack, check, LIMIT
from cachebench.dispatch import SOURCE, read, data, digest, name
from cachebench.shadow import by_day, decisions, expected
from policies.dispatch import folder, order, evidence
from policies.calibrate import OUT, CAL
from policies.shadow import SHADOW
from unified.generate import save

LABELS = sorted(x[3:] for x in order("2025-02-01")[:6])
PAIRS = [(k+"_final", k+"_joint") for k in ("lru","gdsf","avoided")] + [
    ("lru_joint","gdsf_joint"),("lru_joint","avoided_joint"),("gdsf_joint","avoided_joint")]
EDIT = "rolling/edit_neighbors"


def context(r):
    return tuple(r[k] for k in ("tenant","scope","object","mode"))


def comparable(s):
    args = {k:v for k,v in s["bindings"].items() if k not in ("tenant","clock")}
    return pack([args]+[s[k] for k in ("snapshot","columns","rows","sql_sha256","status")])


def provenance(r, earlier, oracle, steps, e, a):
    uid = r["id"]
    check(uid == e["id"] and oracle[uid] == e["sha"], "output mismatch "+uid)
    def prior(src):
        old = earlier[src]
        check(old["at"] < r["at"] and context(old) == context(r) and steps[src], "ineligible "+src)
        return old
    if e["final"]:
        old = prior(e["final"])
        check(oracle[e["final"]] == e["sha"] and steps[uid], "wrong answer")
        check(all(old[k] == r[k] for k in ("intent","params","steps")), "other intent")
    expected_len = 0 if e["final"] else len(steps[uid])
    check(len(e["tools"]) == len(e["ns"]) == len(e["sql"]) == expected_len,"incomplete execution")
    for i,src in enumerate(e["tools"]):
        s = steps[uid][i]
        if src is None:
            check(e["ns"][i] > 0 and ((e["sql"][i] is None)==(s["sql_ms"] is None)), "timing")
            continue
        prior(src)
        check(a.endswith("_joint") and e["ns"][i] == 0 and e["sql"][i] is None, "wrong tool hit")
        t, = [t for t in steps[src] if t["tool"] == s["tool"]]
        check(comparable(s)==comparable(t), "stale or different tool inputs")


def validate(host,day,rs,ref,meta,shadow,root,hashes):
    stamp = sha256(pack(rs)).hexdigest()
    oracle = {k:expected(t) for k,t in ref.items()}
    steps = {k:[s for s in t["steps"] if s["sql_calls"]] for k,t in ref.items()}
    blocks = {}
    for slot,label in enumerate(order(day)):
        p = root/name(host,day,label)
        b = read(p)
        hashes[p.relative_to(root.parent).as_posix()] = digest(p)
        check((b["arm"],b["day"],b["host"],b["slot"],b["limit"])==(label,day,host,slot,LIMIT), "segment")
        check(b["build"] == meta and b["input_sha256"] == stamp, "build or input drift")
        check(len(b["events"])==len(rs) and 0 < b["pools"][0]["peak"] <= LIMIT, "budget")
        check(min(b["warm_ns"], b["cpu_ns"], b["elapsed_ns"]) > 0, "clock")
        a = label[3:]
        check(dict(decisions=decisions(b),pools=b["pools"]) ==
              shadow["checks"][host+"_"+day+"_"+a], "independent replay "+label)
        earlier = {}
        for r,e in zip(rs,b["events"],strict=True):
            provenance(r,earlier,oracle,steps,e,a)
            earlier[r["id"]] = r
        blocks[label] = b
    check(len({(b["hello"]["pid"],b["warm_ns"]) for b in blocks.values()}) == 1,"worker change")
    return blocks,steps


def aggregate(blocks,steps,tools):
    arms, diff = {}, defaultdict(Counter)
    for a in LABELS:
        c = arms[a] = Counter()
        for rep in ("r0","r1"):
            b = blocks[rep+"_"+a]
            c[rep+"_ns"] = b["elapsed_ns"]
            c["elapsed_ns"] += b["elapsed_ns"]/2
            c["cpu_ns"] += b["cpu_ns"]/2
        for k,v in blocks["r0_"+a]["pools"][0].items():
            if k not in ("end","peak"):
                c[k] += v
    for j,(uid,seq) in enumerate(steps.items()):
        # by_day builds the reference in request order. Confirm before positional joins.
        part = {a:[blocks[rep+"_"+a]["events"][j] for rep in ("r0","r1")] for a in LABELS}
        for a,(e,f) in part.items():
            check(uid==e["id"]==f["id"],"positional join")
            c = arms[a]
            c["requests"] += 1
            c["answer_hits"] += int(bool(e["final"]))
            c["tool_hits"] += sum(bool(x) for x in e["tools"])
            c["no_sql_allowed"] += int(bool(seq) and None not in e["tools"])
        for i,s in enumerate(seq):
            tool = s["tool"]
            paid = {a for a,(e,f) in part.items() if not e["final"] and e["tools"][i] is None}
            if not paid:
                continue
            ts = {a:(part[a][0]["ns"][i]+part[a][1]["ns"][i])/2 for a in sorted(paid)}
            weight = fmean(ts.values())
            for a,ns in ts.items():
                unit = Counter(calls=1, backend_ns=ns, matched_ns=weight)
                if s["sql_ms"] is not None:
                    unit["observed_sql_ms"] = (part[a][0]["sql"][i]+part[a][1]["sql"][i])/2
                    unit["fixed_sql_ms"] = s["sql_ms"]
                else:
                    unit["untimed"] = 1
                arms[a].update(unit)
                tools[tool][a].update(unit)
            for left,right in PAIRS:
                c = diff[left+"__"+right]
                if left in paid and right in paid:
                    c["both"] += 1
                    c["common_delta_ns"] += ts[left]-ts[right]
                elif left in paid or right in paid:
                    a,side = (left,"saved") if left in paid else (right,"extra")
                    c[side] += 1
                    c[side+"_ns"] += ts[a]
                    c[side+"_fixed_ns"] += weight
                    if tool==EDIT:
                        c[side+"_edit"] += 1
                        c[side+"_edit_ns"] += ts[a]
    for a,c in arms.items():
        c["outside_backend_ns"] = c["elapsed_ns"]-c["backend_ns"]
        check(c["outside_backend_ns"]>0, "negative overhead")
    for left,right in PAIRS:
        c = diff[left+"__"+right]
        x,y = arms[left],arms[right]
        check(x["calls"]-y["calls"]==c["saved"]-c["extra"], "call mismatch")
        check(abs(x["backend_ns"]-y["backend_ns"]-c["saved_ns"]+c["extra_ns"]-c["common_delta_ns"]) < 1, "service reconciliation")
        c["quicker_days"] = int(x["elapsed_ns"]>y["elapsed_ns"])
    return arms,diff


def summarize(joined=False):
    if joined:
        from policies import efficient as runner
        from policies.join_shadow import joined_days as iterator
        extras = dict(join_sha256=digest(OUT/"join_check.json"),
                      adapter=digest(Path(__file__).with_name("join_shadow.py")))
    else:
        from policies import dispatch as runner
        iterator = by_day
        extras = dict(opportunity_sha256=digest(OUT/"opportunity.json"),
                      factors_sha256=digest(OUT/"factors.json"))
    from policies.collect import folder as complete_folder
    meta,root = runner.evidence(),complete_folder(runner)
    extras["recovery_sha256"]=digest(runner.OUT/"recovery.json")
    shadow = data(runner.OUT/"shadow.json")
    check(shadow["build"]==meta, "wrong shadow build")
    totals = defaultdict(lambda:defaultdict(Counter))
    pairs = defaultdict(lambda:defaultdict(Counter))
    tools = defaultdict(lambda:defaultdict(Counter))
    hashes,days = {}, {}
    for host,day,rs,ref in iterator():
        blocks,steps = validate(host,day,rs,ref,meta,shadow,root,hashes)
        arms,diff = aggregate(blocks,steps,tools)
        domain = rs[0]["scope"]
        w = "week_"+str((int(day[-2:])-1)//7+1)
        days[host+"_"+day] = dict(arms=arms,pairs=diff,order=order(day))
        for key in ["all",domain,w,domain+"_"+w,"day_"+day]:
            for a,c in arms.items():
                totals[key][a].update(c)
            for pair,c in diff.items():
                pairs[key][pair].update(c)
        print(host,day,flush=True)
    for a in LABELS:
        for host,domain in [("gpu04","wiki"),("gpu05","filings")]:
            c = totals[domain][a]
            v = shadow["totals"][host+"_"+a]
            for field in ("calls","tool_hits","answer_hits","untimed","requests"):
                check(c[field] == v.get(field,0),"totals "+field)
            check(abs(c["fixed_sql_ms"]-v["fixed_sql_ms"]) < .001, "SQL weight mismatch")
        check(totals["all"][a]["requests"] == 50101,"requests")
    for left,right in PAIRS:
        for period in ("all","week_1","week_2","week_3","week_4"):
            ds = [totals[f"day_2025-02-{n:02}"] for n in range(1,29)
                  if period=="all" or (n-1)//7+1==int(period[-1])]
            pairs[period][left+"__"+right]["quicker_days"] = sum(
                d[left]["elapsed_ns"]>d[right]["elapsed_ns"] for d in ds)
    check(len(hashes)==672 and len(days)==56 and meta==runner.evidence(),"incomplete")
    save(runner.OUT/"summary.json", dict(
        build=meta, review=digest(Path(__file__)), calibration=digest(runner.CAL),
        shadow_sha256=digest(runner.OUT/"shadow.json"), **extras, reference=digest(SOURCE/"dual/trace.jsonl.gz"),
        definitions={"basis":"Call counts per pass; elapsed, CPU and backend are means of two opposite orders.",
                     "matched_ns":"Mean observed backend cost among all paying arms for the same request and step, applied to each paying arm.",
                     "observed_sql_ms":"Only invocations with SQL instrumentation. Untimed calls remain in backend and CPU totals.",
                     "fixed_sql_ms":"No-cache SQL times with equivalent edit join observations." if joined else "Instrumented SQL from prior no-cache trace; retrospective only.",
                     "pairs":"Left minus right; quicker_days counts days on which right took less elapsed time."},
        verified_outputs=len(LABELS)*2*50101, totals=totals, pairs=pairs, tools=tools, days=days, blocks=hashes))


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--joined",action="store_true")
    summarize(parser.parse_args().joined)
