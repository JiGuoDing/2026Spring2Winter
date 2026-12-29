"""Read-only, streaming cross-check of rank precedents in one February release.

Run from dataset/history: python -B -m scale.independent [results/chain_feb_v4]
The default is scale_feb_v5. No imports from the generators or quality reports.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json


OUT = Path(__file__).resolve().parents[1] / "results" / "scale_feb_v5"
RANK = {"wiki": "growth_top", "filings": "filings/working_capital"}
DETAIL = {
    "growth_calendar": "wiki_calendar",
    "growth_contribution": "wiki_contribution",
    "growth_edits": "wiki_edits",
    "growth_streak_detail": "wiki_streak",
    "growth_edit_overlap": "wiki_edit_overlap",
    "filings/capital_balance": "filings/balance_for_reports",
    "filings/capital_citations": "filings/citations_for_reports",
    "filings/capital_ratios": "filings/liquidity_for_reports",
    "filings/capital_change": "filings/capital_change_for_reports",
}


def fingerprint(*values):
    # Preserve column, row and list order. Only dictionary keys are sorted.
    data = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(data.encode()).hexdigest()


def calculation(r, step):
    args = dict(step["bindings"])
    # Filing clocks control visibility, already recorded in the snapshot.
    # Wiki daily tools use the day snapshot, not the live revision-event count.
    if (args.pop("clock", r["at"]) != r["at"] or args.pop("tenant", r["tenant"]) != r["tenant"]
            or step.get("origin_tenant", r["tenant"]) != r["tenant"]):
        raise ValueError("Wrong receipt clock or tenant: " + r["id"])
    obj = "scope" if r["scope"] == "wiki" else "portfolio"
    if step[obj] != r["object"] or not step["verified"] or step["sql_calls"] != 1:
        raise ValueError("Unexpected scope or unverified calculation: " + r["id"])
    return fingerprint(r["tenant"], r["scope"], step[obj], step[obj + "_sha256"],
                       step["tool"], r["params"], args, step["snapshot"],
                       step["columns"], step["rows"])


def records(out):
    with (gzip.open(out / "requests.jsonl.gz") as requests,
          gzip.open(out / "bindings.jsonl.gz") as bindings,
          gzip.open(out / "dual/trace.jsonl.gz") as trace):
        for raw in zip(requests, bindings, trace, strict=True):
            r, b, t = map(json.loads, raw)
            if not (r["id"] == b["id"] == t["id"] and r["at"] == t["at"]
                    and r.keys() & b.keys() == {"id"}):
                raise ValueError("Misaligned request, binding or trace: " + r["id"])
            yield r | b, t


def counts(c):
    n = c["eligible"]
    return dict(eligible=n, same_whole=c["same_whole"], cross=c["cross"],
                cross_no_whole=c["cross_no_whole"],
                cross_rate=c["cross"] / n if n else None,
                cross_no_whole_rate=c["cross_no_whole"] / n if n else None,
                from_another_chain=c["from_another_chain"],
                from_standard_task=c["from_standard_task"])


def concentration(c):
    key, n = c.most_common(1)[0]
    return dict(distinct=len(c), top=key, count=n, share=n / c.total())


def audit(out=OUT):
    """Count qualifying later requests, never pairs. Keep history across weeks."""
    seen = set()
    last = ("", "")
    history = defaultdict(list)
    overall = Counter()
    groups = defaultdict(lambda: defaultdict(Counter))
    peaks = {name: defaultdict(Counter) for name in ("cross", "cross_no_whole")}
    for r, t in records(Path(out)):
        at, rid, user, intent = r["at"], r["id"], r["user"], r["intent"]
        if (rid in seen or (at, rid) <= last or not at.startswith("2025-02-")
                or len(at) != 20 or not at.endswith("Z")):
            raise ValueError("Duplicate, unordered or non-February request: " + rid)
        last = at, rid
        seen.add(rid)
        if r["action"] != "independent" or t["status"] != "ok":
            continue
        domain = r["scope"]
        rank = RANK[domain]
        target = intent in DETAIL
        if not target and rank not in r["steps"]:
            continue
        if ([s["tool"] for s in t["steps"]] != r["steps"]
                or (target and r["steps"] != [rank, DETAIL[intent]])):
            raise ValueError("Unexpected rank execution path: " + rid)
        first = t["steps"][r["steps"].index(rank)]
        if not first["rows"]:
            if target:
                raise ValueError("Successful detail request without a rank: " + rid)
            continue
        key = calculation(r, first)
        prior = history[key]
        detail = None
        if target:
            detail = calculation(r, t["steps"][1])
            # The most recent eligible cross-intent source is used for attribution
            # only. An older whole-task precedent must still exclude this target.
            source = None
            whole = False
            for when, who, what, result in prior:
                if when >= at or who == user:
                    continue
                if what != intent:
                    source = who, what
                elif result == detail:
                    whole = True
            event = Counter(eligible=1, same_whole=int(whole))
            scope = domain + "/" + r["object"]
            if source:
                event["cross"] = 1
                if not whole:
                    event["cross_no_whole"] = 1
                    event["from_another_chain" if source[1] in DETAIL else "from_standard_task"] = 1
                for name, dist in peaks.items():
                    if event[name]:
                        dist["rank"][key] += 1
                        dist["day_scope"][at[:10] + "/" + scope] += 1
                        dist["scope"][scope] += 1
                        dist["source_user"][source[0]] += 1
                        dist["target_user"][user] += 1
            overall.update(event)
            week = str(1 + (int(at[8:10]) - 1) // 7)
            for group, label in (("by_domain", domain), ("by_week", week),
                                 ("by_domain_week", domain + "/" + week),
                                 ("by_tenant", r["tenant"]), ("by_intent", intent),
                                 ("by_object_reason", r["object_reason"])):
                groups[group][label].update(event)
        prior.append((at, user, intent, detail))

    return dict(requests=len(seen), overall=counts(overall),
                concentration={name: {k: concentration(c) for k, c in dist.items()}
                               for name, dist in peaks.items()},
                **{name: {k: counts(c) for k, c in sorted(table.items())}
                   for name, table in groups.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", nargs="?", type=Path, default=OUT)
    print(json.dumps(audit(parser.parse_args().out), indent=2))
