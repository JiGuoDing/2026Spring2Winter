"""Repeat the equivalence audit on the signed merged replay, including every old step."""
from collections import Counter
from contextlib import ExitStack
import gzip
import json

from expanded.wiki import _digest
import wiki_equiv30 as w
from wiki_equiv30 import ROOT, require, digest
from wiki_equiv30_boundaries import SUM, sha
from wiki_equiv30_linked import Clock, key, group_key
from wiki_equiv30_audit import Audit, contract, Occurrence, validate_parent


LINKED = "e1647da0cfcc20e209cfe245e9a1966aa197ef361803f7c540b14b4baf15f7f0"
BASE = "b0a5a7f70e8182a085e5fef2c397a37de7ce4feb9f1a2ada2a7ad835dacaa007"
FOLDER = ROOT/"results/linked30"
OUT = ROOT/"results/wiki_equiv30_linked.json"


def signed():
    x = w.checked("results/linked30/summary.json",LINKED)
    previous = w.checked("results/wiki_equiv30.json",BASE)
    require(x["previous_sha256"] == previous["summary_sha256"] == SUM, "parent changed")
    receipt = json.loads((ROOT/"private/linked30/verified.json").read_bytes())
    require(receipt["summary_sha256"] == LINKED and receipt["ordered_prior_bytes"] and
            receipt["independent_results"] and receipt["parent_sha256"] == SUM, "unverified merge")
    for name, expected in previous["scripts"].items():
        require(sha(ROOT/name) == expected, "baseline audit changed")
    for name, expected in x["files"].items():
        require(sha(FOLDER/name) == expected, "merged input drift")
    for name in ("continuity/pages.py","affinity/pages.py","linked30/wiki.py"):
        require(sha(ROOT/name) == x["code"][name], "linked adapter drift")
    return x


def merged():
    with ExitStack() as stack:
        files = [stack.enter_context(gzip.open(FOLDER / f"{name}.jsonl.gz"))
                 for name in ("requests","bindings","trace")]
        previous, seen = "", set()
        for a,b,c in zip(*files,strict=True):
            r,d,t = json.loads(a), json.loads(b), json.loads(c)
            require(r["id"] == d["id"] == t["id"] and r["at"] == t["at"] >= previous
                    and r["id"] not in seen and r.keys() & d.keys() == {"id"}, "request mismatch")
            seen.add(r["id"])
            previous = r["at"]
            yield r | d,t


def checked_keys(clock, r, steps, pos):
    s = steps[pos]
    group = clock.bind(r,s)
    keys = {mode:key(r,s,mode) for mode in ("strict","dependency","unsafe")}
    keys["group"] = keys["dependency"] if group is None else group_key(r,s,group)
    require(all(keys.values()), "ungranted execution")
    if s["tool"] in w.LINKS:
        require(pos == 1 and s["input_snapshot"] == steps[0]["input_snapshot"], "wrong linked source")
    validate_parent(r,s,pos,steps)
    rows = s["rows"]
    require(s["verified"] and s["sql_calls"] == 1 and s["status"] == ("ok" if rows else "empty")
            and s["reference_sha256"] == _digest(rows), "independent ordered verification mismatch")
    return keys, Occurrence(r["id"],r["at"],r["intent"],r["user"],r["action"],pos,
                            s["as_of"],s["snapshot"],s.get("input_snapshot"),group,len(rows),
                            digest([s["columns"], rows]).hex())


def run():
    x = signed()
    clock = Clock()
    population, linked_steps, audit = Counter(), Counter(), Audit()
    for r,t in merged():
        population["all"] += 1
        if r["scope"] != "wiki":
            continue
        population["wiki"] += 1
        linked = r["action"] == "linked_review"
        population["linked"] += int(linked)
        steps = t["steps"]
        require([s["tool"] for s in steps] == r["steps"][:len(steps)] and 1 <= len(steps) <= 2, "tool chain")
        for pos,s in enumerate(steps):
            keys,occ = checked_keys(clock,r,steps,pos)
            before = audit.counts.copy() if linked else None
            audit.add(s["tool"],keys,occ)
            if linked:
                linked_steps.update({k:v-before[k] for k,v in audit.counts.items()})
    counts = x["counts"]["combined"]
    require(population["all"] == counts["requests"] and population["wiki"] == counts["by_domain"]["wiki"],
            "request count")
    audit.verify({t:counts["by_tool"][t] for t in w.SQL})
    return dict(summary_sha256=LINKED,baseline_report_sha256=BASE,
                scripts={name:sha(ROOT/name) for name in ("wiki_equiv30_linked.py","wiki_equiv30_check_linked.py")},
                definition="Same step-level definitions as wiki_equiv30.json. Includes all scheduled and linked "
                           "reviews in chronological order. Linked steps compare against any earlier request. "
                           "Constructed users and arrivals over historical data. No cache replay or LLM calls.",
                population=population,all_steps=audit.counts,new_linked_steps=linked_steps,by_tool=audit.by_tool,
                by_mode=audit.by_kind,examples=audit.examples,
                additional_contracts={t:contract(t) for t in sorted(w.LINKS)})


if __name__ == "__main__":
    report = run()
    print(report["population"],report["all_steps"],flush=True)
    encoded = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()
    if OUT.exists():
        require(OUT.read_bytes() == encoded, "existing report differs")
    else:
        with OUT.open("xb") as out:
            out.write(encoded)
