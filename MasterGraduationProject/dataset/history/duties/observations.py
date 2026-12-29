"""Describe recorded periodic requests only. No new questions, tasks or trigger logic.

From dataset/history use python -B -m duties.observations --check.
--create creates the observation file once and never overwrites it.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
import json

from followup.observations import profiles
from revisit.observations import ROOT, content, digest, provenance, require, returns


OUT = ROOT / "results/duties_observations.json"
GROUPED = {"ref_distribution", "filings/publication_batches", "filings/period_coverage"}
ANNUAL = {"filings/asset_brief", "filings/latest_report"}
NOTES = {
    "scope": "Only the 28 UTC days of observed periodic roots in scale_feb_v5. One root per subscriber per day. Real historical responses to constructed schedules. No case, alert, closure, role, reading, action, deadline or report inferred.",
    "task": "Classify by periodic root intent. All roots counted even if empty or denied. Missing counter fields mean zero within an applicable population. The three group-only intents do not expose individual IDs.",
    "child": "By parent ID and session. follow_current is an explicit question. resend is a repetition. none means no recorded child of either kind. No_explicit = none plus resend. Generated follow-ups are restricted to two ranking families and cannot estimate demand.",
    "change": "Same user's consecutive UTC-day roots, both authorized. Compare status, derived, ordered tools, table statuses, column names and ordered rows including business dates. Ignore receipt metadata and wording. Classify by the second root's child.",
    "objects": "Union distinct page_id or CIK across all tables per authorized periodic root. No title inference. Aggregate rows cannot identify companies or pages. Empty means zero returned IDs. A denial is excluded, never treated as empty.",
    "object_change": "Compare visible IDs and their per-tool row multisets on consecutive authorized days, ignoring position. Changed IDs are the union of entries, exits and retained IDs with changed row contents. A rank exit does not establish loss of the underlying fact. Moving windows can change rows without a business event.",
    "same_day": "Later independent root by the same user, strictly later UTC timestamp on that date. Same object means identical roster label, not necessarily the same rows or intent. Even exact questions are unlinked and not counted as children. Includes unsuccessful requests.",
    "next": "Next day's scheduled root is a different session. Pair counts classified by earlier root child. End means no next day in the trace. Blocked means at least one denial. The ID retention denominator requires a nonempty earlier root and an authorized next root. All explicit children here retain first-table IDs in order. No prior answer consumption implied.",
    "frequency": "Root counts are user-days, not independent events. Later_* counts roots with at least one later independent question. Multi means at least two. Changed-object totals can exceed the rank size because entries and exits count separately. By-pair first means no earlier scheduled root in this release.",
    "filings": "Adjacent authorized periodic latest_report and asset_brief only. Match CIK on first tables. One observation per user, date and changed accession. Deduplicate by CIK, old and new accession. Cross-tenant overlap is descriptive and grants no right to reuse. Only asset_brief exposes change_usd. No claim of earlier historical availability.",
}


def by_object(t, field):
    """Position-free representation of each labeled object's returned business cells."""
    require(t["status"] != "denied", "unauthorized")
    result = defaultdict(list)
    for s in t["steps"]:
        i = s["columns"].index(field)
        for row in s["rows"]:
            require(row[i] is not None, "missing ID")
            result[row[i]].append(json.dumps([s["tool"], s["columns"], row], separators=(",", ":")))
    return {k: sorted(v) for k, v in result.items()}


def differences(left, right):
    stay = left.keys() & right.keys()
    changed = sum(left[k] != right[k] for k in stay)
    new = len(right.keys() - left.keys())
    gone = len(left.keys() - right.keys())
    return dict(entered=new, exited=gone, retained=len(stay), retained_changed=changed,
                affected=new + gone + changed)


def versions(old, new):
    def index(t):
        first = t["steps"][0]
        require(first["tool"] == "filings/latest_report", "not an annual list")
        table = {x[0]: x[3] for x in first["rows"]}
        require(len(table) == len(first["rows"]), "duplicate CIK")
        return table
    left, right = index(old), index(new)
    require(left.keys() == right.keys(), "company list changed")
    return [(k, left[k], right[k]) for k in sorted(left) if left[k] != right[k]]


def inspect(roots, trace, recent, r, t, events, examples):
    uid, i, when = r["user"], r["intent"], r["at"]
    today = date.fromisoformat(when[:10])
    k = r["id"]
    f = {"user": uid, "intent": i, "day": str(today), "status": t["status"], "child": "none",
         "later": Counter(), "pair": "first", "next": "end", "updates": 0}
    roots[k] = f
    ids = None
    if i not in GROUPED and t["status"] != "denied":
        ids = by_object(t, "page_id" if r["scope"] == "wiki" else "cik")
        f["n"] = len(ids)
    if uid in recent:
        p, h, left = recent[uid]
        before = roots[p["id"]]
        require(today == date.fromisoformat(before["day"]) + timedelta(days=1)
                and p["session"] != r["session"] and all(r[x] == p[x] for x in
                    ("tenant", "intent", "object", "steps", "params", "mode")), "subscription drift")
        state = "blocked" if "denied" in (h["status"], t["status"]) else (
            "changed" if content(h) != content(t) else "unchanged")
        before["next"] = f["pair"] = state
        if ids is not None and left is not None:
            d = differences(left, ids)
            f["diff"] = d
            before["next_ids"] = d
            if before["child"] == "follow_current" and d["exited"] > 0:
                examples.setdefault(i, dict(root=p["id"], child=before["child_id"], next=k,
                                            original_ids=list(left), next_ids=list(ids),
                                            exited_ids=sorted(left.keys() - ids.keys())))
        if i in ANNUAL and state != "blocked":
            updated = versions(h, t)
            f["updates"] = len(updated)
            for key in updated:
                events[key].append((k, r["tenant"]))
    recent[uid] = (r, t, ids)
    trace[uid] += 1


def summarize(items):
    counts = Counter()
    by_pair, by_next, incidence = defaultdict(Counter), defaultdict(Counter), defaultdict(set)
    intent_fields = defaultdict(Counter)
    per_user = Counter({f["user"]: 0 for f in items})
    for f in items:
        a, state = f["child"], f["pair"]
        counts[a] += 1
        counts["roots"] += 1
        counts["no_explicit"] += a != "follow_current"
        counts[f["status"]] += 1
        by_pair[state][a] += 1
        by_next[a][f["next"]] += 1
        incidence[a].add(f["user"])
        if state == "changed":
            per_user[f["user"]] += 1
            incidence["changed"].add(f["user"])
            incidence["days_with_change"].add(f["day"])
        for key in f["later"]:
            counts["later_" + key] += 1
            if a == "none":
                counts["none_later_" + key] += 1
        if "n" in f:
            counts["id_roots"] += 1
            counts["id_count"] += f["n"]
            counts["multi_id_roots"] += f["n"] >= 2
            counts["max_ids"] = max(counts["max_ids"], f["n"])
        if "diff" in f:
            d = f["diff"]
            counts["id_pairs"] += 1
            counts["multi_affected"] += d["affected"] >= 2
            counts["multi_entered"] += d["entered"] >= 2
            counts["max_affected"] = max(counts["max_affected"], d["affected"])
            counts["max_entered"] = max(counts["max_entered"], d["entered"])
            if d["affected"] >= 2:
                intent_fields["multi_affected_child"][a] += 1
            if d["entered"] >= 2:
                intent_fields["multi_entered_child"][a] += 1
        if "next_ids" in f and f["n"] > 0:
            d = f["next_ids"]
            row = intent_fields["next_after_" + a]
            row["nonempty_with_authorized_next"] += 1
            row["all_original_ids_retained"] += d["exited"] == 0
            row["some_original_ids_lost"] += d["exited"] > 0
            row["no_common_id"] += d["retained"] == 0
            row["original_ids"] += f["n"]
            row["retained_ids"] += d["retained"]
    counts["users"] = len({f["user"] for f in items})
    counts["users_without_explicit"] = counts["users"] - len(incidence["follow_current"])
    counts["users_with_change"] = len(incidence["changed"])
    counts["days_with_change"] = len(incidence["days_with_change"])
    return dict(counts=dict(counts), users_by_changed_days={str(k): v for k, v in Counter(per_user.values()).items()},
                child_by_pair={k: dict(v) for k, v in by_pair.items()},
                next_by_child={k: dict(v) for k, v in by_next.items()},
                **{k: dict(v) for k, v in intent_fields.items()})


def filing_summary(roots, events, only_brief):
    transitions, observations, dates = [], Counter(), Counter()
    for key, records in sorted(events.items()):
        uses = [(k, tenant) for k, tenant in records if not only_brief or roots[k]["intent"] == "filings/asset_brief"]
        if not uses:
            continue
        users = {roots[k]["user"] for k, _ in uses}
        days = {roots[k]["day"] for k, _ in uses}
        require(len(users) == len(uses) and len(days) == 1, "repeated or asynchronous transition")
        transitions.append(dict(cik=key[0], old=key[1], new=key[2], day=next(iter(days)),
                                users=len(users), tenants=sorted({x for k, x in uses})))
        observations.update(k for k, _ in uses)
        dates[next(iter(days))] += 1
    require(all(roots[k]["updates"] == n for k, n in observations.items()), "update count")
    top = max(observations, key=lambda k: (observations[k], k))
    return dict(transitions=transitions, distinct=len(transitions), days_with_updates=len(dates),
                distinct_by_day=dict(dates), observations=sum(observations.values()),
                roots=len(observations), users=len({roots[k]["user"] for k in observations}),
                roots_by_updates={str(k): v for k, v in Counter(observations.values()).items()},
                multi_update_roots=sum(n >= 2 for n in observations.values()),
                max_updates=max(observations.values()), example_root=top,
                child=dict(Counter(roots[k]["child"] for k in observations)),
                cross_tenant_transitions=sum(len(x["tenants"]) > 1 for x in transitions))


def build():
    proof = provenance()
    users, _, _ = profiles(proof)
    proof["code_sha256"]["duties/observations.py"] = digest(ROOT / "duties/observations.py")
    proof["code_sha256"]["duties/test_observations.py"] = digest(ROOT / "duties/test_observations.py")
    roots, recent, events, examples = {}, {}, defaultdict(list), {}
    trace, actions = Counter(), Counter()
    for r, t in returns():
        a, u = r["action"], r["user"]
        actions[a] += 1
        if a == "periodic":
            require(r["object_reason"] == "subscription" and r["parent"] is None, "periodic")
            inspect(roots, trace, recent, r, t, events, examples)
        elif r["parent"] in roots:
            f = roots[r["parent"]]
            p = recent[u][0]
            require(p["id"] == r["parent"] and f["child"] == "none" and a in ("resend", "follow_current")
                    and p["session"] == r["session"] and f["day"] == r["at"][:10], "unexpected child")
            f["child"] = a
            f["child_id"] = r["id"]
            if a == "follow_current":
                h = recent[u][1]
                require(h["status"] == t["status"] and [x[0] for x in h["steps"][0]["rows"]] ==
                        [x[0] for x in t["steps"][0]["rows"]], "changed follow-up membership")
        elif a == "independent" and u in recent:
            p = recent[u][0]
            if r["at"][:10] == p["at"][:10] and r["at"] > p["at"]:
                later = roots[p["id"]]["later"]
                later["any"] += 1
                if p["object"] == r["object"]:
                    later["same_roster"] += 1
                    if p["intent"] == r["intent"] and p["params"] == r["params"]:
                        later["same_task"] += 1
    require(sum(actions.values()) == 50101 and set(trace.values()) == {28} and
            set(trace) == {k for k, u in users.items() if u["calendar"]}, "calendar")
    grouped = defaultdict(list)
    for f in roots.values():
        grouped[f["intent"]].append(f)
    return {**proof, "definitions": NOTES, "requests": sum(actions.values()), "group_only": sorted(GROUPED),
            "overall": summarize(roots.values()), "tasks": {i: summarize(v) for i, v in grouped.items()},
            "asset_brief": filing_summary(roots, events, True), "annual_lists": filing_summary(roots, events, False),
            "first_exit_after_follow": examples}


def read():
    return json.loads(OUT.read_bytes())


def check():
    result = build()
    require(result == read(), "different subscription observations")
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--create", action="store_true")
    mode.add_argument("--check", action="store_true")
    if parser.parse_args().create:
        obj = build()
        encoded = json.dumps(obj, allow_nan=False, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
        with OUT.open("xb") as f:
            f.write(encoded.encode())
    else:
        obj = check()
    print(obj["overall"]["counts"])
