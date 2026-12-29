"""Read-only observations on existing periodic roots and explicit children."""
from collections import Counter, defaultdict
from datetime import datetime
import json
from statistics import median

from revisit.observations import ROOT, SOURCE, annual, content, digest, provenance, require, returns


PROFILES = {
    "unified_feb_v1": "6a45dea0aae48c6bf531f7e517dd367005c75ead5e7070fba4b6d716c33aa7e4",
    "expanded_feb_v2": "f8414f1a1ec64359d41554172684c70d83aaf7c3e16a96f2ef4f13e5d64ecc03",
    "scale_feb_v5": "7a08c3d3e1ba7ffc42ef8b938e642dfb33019aadfb463bf8bcaec046b9dfa44e",
}
DEFINITIONS = {
    "source": "Constructed users, schedules and questions. Archived historical tool responses. No simulated follow-ups.",
    "profiles": "Calendar identifies a daily subscription. Focus, usual object, habitual task and preferred parameters are checked against every periodic root.",
    "reporter": "Sampled modifier for eligible independent questions only. Wiki two-table probability .65 vs .22 in live/generate.py. Added chain/scale cohorts use .65 vs .36 for eligible independent rank detail. Not a profession, duty, delivery or demand label.",
    "periodic": "One fixed task per subscriber, paired on successive UTC dates by user. Gaps are between at timestamps in seconds. A pair containing denial is excluded from content and rank comparisons.",
    "content": "Status, derived and ordered tables (tool, status, columns, rows). All cells retained including business dates and filing IDs. Excludes metadata such as timestamps, snapshots, bindings and timings.",
    "rank": "Compare only first-table ordered page IDs. Reordered means same members, different order, regardless of metric changes.",
    "follow_current": "Explicit children of periodic roots by parent ID. Recompute current rankings under inherited criteria, then check or extend details. No comparison to an earlier delivered response. Resends counted separately.",
    "asset_updates": "Only adjacent authorized periodic filings/asset_brief. Deduplicate company transitions by (CIK, old accession, new accession). Newly computable means change_usd changed from null to known. Null describes this data, not real-world absence.",
}


def profiles(proof):
    raw = []
    for folder, pin in PROFILES.items():
        path = ROOT / "results" / folder / "users.json"
        require(digest(path) == pin, "user archive drift")
        proof["inputs_sha256"][path.relative_to(ROOT).as_posix()] = pin
        raw.append(json.loads(path.read_bytes()))
    first, desks, scale = raw
    users = {x["user"]: x for x in first}
    assignments = {x["user"]: x for x in desks}
    roles = dict(scale["inherited"]["inherited"])
    for group in [scale["inherited"]["additional"], *scale["additional"]]:
        users.update((x["user"], x) for x in group["users"])
        assignments.update((x["user"], x) for x in group["desks"])
        roles.update(group["roles"])
    require(users.keys() == assignments.keys() == roles.keys() and len(users) == 780, "profile coverage")
    pins = json.loads((SOURCE / "manifest.json").read_bytes())["input_sha256"]
    for k in ("unified", "expanded", "live", "chain", "scale"):
        name = k + "/generate.py"
        require(digest(ROOT / name) == pins[name], name)
        proof["inputs_sha256"][name] = pins[name]
    for name in ("revisit/observations.py", "followup/observations.py"):
        proof["code_sha256"][name] = digest(ROOT / name)
    return users, assignments, roles


def intervals(values):
    return dict(count=len(values), minimum=min(values), median=median(values),
                maximum=max(values), exactly_24h=values.count(86400))


def rank_change(old, new):
    ids = lambda t: [x[0] for x in t["steps"][0]["rows"]]
    left, right = ids(old), ids(new)
    if set(left) != set(right):
        return "different_members"
    return "same_order" if left == right else "reordered"


def asset_changes(old, new, stats, updates):
    before, after = annual(old), annual(new)
    require(before.keys() == after.keys(), "company membership")
    for cik, x in before.items():
        y = after[cik]
        if x["accession"] == y["accession"]:
            continue
        stats["updated_company_rows"] += 1
        added = x["change_usd"] is None and y["change_usd"] is not None
        stats["newly_computable_rows"] += int(added)
        key = (cik, x["accession"], y["accession"])
        detail = dict(cik=cik, symbol=y["symbol"], old=key[1], new=key[2], newly_computable=added,
                      prior_held=y["prior_held"], prior_assets=y["prior_assets"], latest_assets=y["latest_assets"])
        require(updates.setdefault(key, detail) == detail, "conflicting filing facts")


def build():
    proof = provenance()
    users, assignments, roles = profiles(proof)
    last, roots, updates = {}, {}, {}
    tasks, children = defaultdict(Counter), defaultdict(Counter)
    origins, by_status, checks, resends = Counter(), Counter(), Counter(), Counter()
    times, gaps = [], []
    parent_users = defaultdict(set)
    daily = Counter()
    for r, t in returns():
        u, i, a = r["user"], r["intent"], r["action"]
        now = datetime.fromisoformat(r["at"][:-1])
        if ((a in ("periodic", "follow_current") and i == "rank_then_check") or
                (a == "periodic" and i == "screen_comparison")):
            outcomes = [row[-1] for row in t["steps"][0]["rows"]]
            checks[a + "/" + i] += 1
            require(set(outcomes) <= {"below", "cited"}, "new screening outcome")
        if a == "periodic":
            profile = users[u]
            require(profile["calendar"] and profile["habitual"] == i and profile["preferred"] == r["params"]
                    and profile["focus"] == r["topic"] and assignments[u]["usual_object"] == r["object"]
                    and r["object_reason"] == "subscription" and now.hour == 8
                    and all(profile[k] == r[k] for k in ("tenant", "scope", "language")), "subscription mismatch")
            roots[r["id"]] = (i, now, u, r["session"], t["status"])
            daily[u] += 1
            stats = tasks[i]
            stats["requests"] += 1
            stats[t["status"]] += 1
            if i == "screen_comparison":
                stats["empty_second_table"] += int(not t["steps"][1]["rows"])
                stats["empty_new_page_ids"] += int(not t["derived"]["new_page_ids"])
            if u not in last:
                stats["users"] += 1
            else:
                prev, old = last[u]
                require((now.date() - prev.date()).days == 1, "missing scheduled day")
                gaps.append(int((now - prev).total_seconds()))
                if "denied" not in (old["status"], t["status"]):
                    stats["visible_pairs"] += 1
                    stats["changed"] += int(content(old) != content(t))
                    if i in ("growth_top", "screen_comparison", "rank_then_check"):
                        stats[rank_change(old, t)] += 1
                    if i == "filings/asset_brief":
                        asset_changes(old, t, stats, updates)
            last[u] = (now, t)
        elif r["parent"] in roots:
            source, start, uid, session, state = roots[r["parent"]]
            require(u == uid and session == r["session"] and now > start, "parent")
            if a == "resend":
                resends[source] += 1
                continue
            require(a == "follow_current" and state == t["status"], "unexpected transition")
            times.append(int((now - start).total_seconds()))
            origins[source] += 1
            parent_users[source].add(u)
            children[i][state] += 1
            by_status[state] += 1
    require(set(last) == {u for u, role in users.items() if role["calendar"]} and set(daily.values()) == {28}, "schedule")
    subscribers = dict(users=len(last), roots=len(roots), days=28, utc_hour=8, interval_seconds=intervals(gaps),
                       reporter=sum(roles[u]["reporter"] for u in last),
                       domains=dict(Counter(users[u]["scope"] for u in last)),
                       languages=dict(Counter(users[u]["language"] for u in last)))
    follows = dict(total=len(times), status=dict(by_status), sources=dict(origins), interval_seconds=intervals(times),
                   users_by_source={k: len(v) for k, v in parent_users.items()},
                   by_intent={k: dict(v) for k, v in children.items()}, resends=sum(resends.values()))
    missing = [updates[key] for key in sorted(updates) if not updates[key]["newly_computable"]]
    return {**proof, "definitions": DEFINITIONS, "periodic": subscribers, "periodic_follow_current": follows,
            "tasks": {k: dict(v) for k, v in tasks.items()}, "first_tables_only_below_or_cited": dict(checks),
            "asset_updates": dict(distinct=len(updates), newly_computable=len(updates)-len(missing), other=missing)}
