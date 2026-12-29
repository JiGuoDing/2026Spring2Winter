"""Create one follow-on assignment from an owner's prior observations, never from future results."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import gzip
import json
from pathlib import Path

from affinity import workflows as w
from track import build
from unified.generate import digest, lines, pin, load_lines
from unified.replay import require

HISTORY = Path(__file__).resolve().parents[1]
BASE = HISTORY / "results/grow29"
ROOT = HISTORY / "results/linked30"
PRIVATE = HISTORY / "private/linked30"
PIN = "b401b2c00887bbf8743fa441327e69f411135f42d3ddf1659bc746138b67a623"
DESKS = HISTORY / "results/expanded_feb_v2/users.json"
DESK_SHA = "f8414f1a1ec64359d41554172684c70d83aaf7c3e16a96f2ef4f13e5d64ecc03"
DAY = timedelta(days=1)
STOP = date(2025,3,1)
PATHS = {parent: child for child, (parent, _) in w.PATHS.items()}
require(len(PATHS) == 9 and not {"growth_top", "filings/working_capital"} & PATHS.keys(), "catalog conflict")
RULES = {
    "repeat_leaders": "Repeated entries on the daily watchlist warrant a peak-day and revision review.",
    "rolling/edit_clusters": "A concentrated revision period calls for checking comparable traffic on either side.",
    "rolling/edit_neighbors": "Wait until incomplete two-day follow-up intervals can be observed, then check the current list.",
    "extended/unmatched_runs": "Distinguish missing runs by matching evidence and edits.",
    "filings/publication_batches": "A newly observed publication batch calls for issuer and filing details.",
    "filings/question_versions": "Check citations attached to amended or superseded reports.",
    "filings/period_coverage": "Locate statements behind incomplete amounts or outstanding corrections.",
    "filings/ranked_evidence": "Compare cash coverage for issuers appearing in the analyst's ranking.",
    "filings/current_share": "Check each newly observed period pair against change in the current ratio.",
}
require(set(RULES) == PATHS.keys(), "missing mandate")
SETTINGS = dict(origin=PIN, assignments=DESK_SHA, tools=PATHS, rules=RULES,
                responsibilities="Own-desk independent summaries or explicitly subscribed summaries. No resends or children.",
                prior="Only previously authorized, verified, nonempty summaries. Request time plus one hour is a delivery convention.",
                when="First UTC 08 inbox on or after availability. Incomplete edit follow-up waits for two subsequent days.",
                opening="An observed item opens once per user, tenant, scope and mandate within February.",
                coalesce="Pending requests with same owner, scope, task parameters and inbox date are combined.",
                delivery="Rerun the original question at the current cutoff, then use that output for new details.",
                stop_exclusive=str(STOP), source="Constructed duties and schedule, no empirical follow-up probabilities.")


def read(path):
    return json.loads(path.read_bytes())


def base():
    mark = read(HISTORY/"private/grow29/verified.json")
    require(mark["summary_sha256"] == PIN == digest(BASE/"summary.json") and
            mark["ordered_prior_bytes"] and mark["full_trigger_replay"] and mark["requests"] == 101716,
            "unexpected starting version")
    old = read(BASE/"summary.json")
    require(all(digest(BASE / name)==h for name,h in old["files"].items()), "original release changed")
    return old


def assignments():
    require(digest(DESKS) == DESK_SHA, "original work assignments")
    groups = [read(DESKS)]
    node = read(BASE/"users.json")
    while "inherited" in node:
        more = node["additional"]
        groups.extend(g["desks"] for g in (more if isinstance(more,list) else [more]))
        node = node["inherited"]
    profiles = {entry["user"]:entry["desk"] for group in groups for entry in group}
    require(len(profiles) == sum(map(len,groups)) == 1560 and set(node)=={p["user"] for p in groups[0]},
            "assignment mismatch")
    return profiles


def original():
    with gzip.open(BASE/"requests.jsonl.gz") as q, gzip.open(BASE/"bindings.jsonl.gz") as b, \
            gzip.open(BASE/"trace.jsonl.gz") as t:
        for raw in zip(q,b,t,strict=True):
            public, binding = map(json.loads, raw[:2])
            if binding["intent"] not in PATHS:
                continue
            trace = json.loads(raw[2])
            require(public["id"] == binding["id"] == trace["id"] and public["at"] == trace["at"],
                    "misaligned source")
            yield public | binding, trace


def issues(parent, step):
    """Visible subject identities, independent of the eventual detail result and its direction."""
    rows = step["rows"]
    if parent=="repeat_leaders":
        return [(r[0], step["bindings"]["stop"]) for r in rows]
    if parent=="rolling/edit_clusters":
        return [tuple(r[:3]) for r in rows]
    if parent=="rolling/edit_neighbors":
        last = date.fromisoformat(step["bindings"]["stop"]) - DAY
        return [(p,d) for p,d,*_ in rows if date.fromisoformat(d) + 2*DAY > last]
    if parent=="extended/unmatched_runs":
        return [tuple(r[:3]) for r in rows]
    if parent=="filings/current_share":
        return [tuple(r[:3]) for r in rows]
    if parent=="filings/question_versions":
        return [tuple(r[:4]) for r in rows if r[2] or not r[3]]
    if parent=="filings/period_coverage":
        return [tuple(r) for r in rows if r[2] or min(r[3:]) < r[1]]
    require(parent in ("filings/publication_batches","filings/ranked_evidence"),"unknown subject")
    return [tuple(r[:2]) for r in rows]


def inbox(r, fresh):
    delivered = datetime.fromisoformat(r["at"][:-1]) + timedelta(hours=1)
    day = delivered.date()
    if delivered > datetime.combine(day,datetime.min.time())+timedelta(hours=8):
        day += DAY
    if r["intent"]=="rolling/edit_neighbors":
        day = max(day,max(date.fromisoformat(d)+4*DAY for _,d in fresh))
    seed = build.encode(["linked30", r["user"], r["intent"], r["object"], r["params"], str(day)])
    second = int.from_bytes(sha256(seed).digest()[:8],"big") % 3600
    return datetime.combine(day,datetime.min.time())+timedelta(hours=8,seconds=second)


def formulate(r, at):
    parent, scope, params = r["intent"], r["object"], r["params"]
    child = PATHS[parent]
    if r["scope"] == "wiki":
        module, _ = w.PAGE_TOOLS[child]
        _, bounds = w._page_bounds(child, scope, params, w._instant(at), r["tenant"])
        text = module.text(parent, scope, bounds)
    else:
        # Rendering a question requires no protected data, even when the user's grant has expired.
        text = w._reports(child, scope, params, at, r["tenant"])
    lang = r["language"]
    message = text[lang]
    if r["scope"] == "filings":
        if lang=="zh":
            message = message.replace("截至 "+at+"，","按提问时可读的资料，",1)
        else:
            message = message.replace("As of "+at+", ","As of now, ",1)
    session = at[:10]+"_"+r["user"]+"_linked_"+r["id"]
    return dict(id=session+"-0",at=at,session=session,parent=None,text=message,language=lang,
                user=r["user"],tenant=r["tenant"],scope=r["scope"],object=scope,params=params.copy(),
                intent=child,topic=r["topic"],steps=[parent,child],mode=r["mode"],action="linked_review",
                source_request=r["id"],source="constructed_from_prior_summary",object_reason="observed_object",
                deliverable="refresh_and_diagnose")


def plan(pairs, desks):
    requested, cases, opened = [], [], {}
    seen = defaultdict(set)
    previous = None
    for r, t in pairs:
        parent = r["intent"]
        if parent not in PATHS:
            continue
        pos = r["at"], r["id"]
        require((previous is None or previous < pos) and t["id"] == r["id"] and t["at"]==r["at"], "source order")
        previous = pos
        step = t["steps"][0]
        require(r["steps"][0]==parent==step["tool"] and step["verified"],"unexpected source")
        case = dict(source=r["id"], source_at=r["at"], scope=r["scope"], parent=parent, child=PATHS[parent],
                    desk=desks[r["user"]], action=r["action"], object=r["object"])
        cases.append(case)
        if r["action"] not in ("periodic","independent") or r["parent"] is not None:
            case.update(state="prior_followup_or_resend")
            continue
        if r["action"]=="independent" and r["topic"]!=case["desk"]:
            case.update(state="other_desk")
            continue
        if t["status"]=="denied":
            require(not step["rows"] and not step["sql_calls"], "denied source leaked data")
            case.update(state="denied_source")
            continue
        if not step["rows"]:
            case.update(state="empty_source")
            continue
        require(len(t["steps"]) == 1 and step["status"]==t["status"]=="ok" and step["sql_calls"]==1,
                "source not delivered")
        owner = (r["tenant"], r["user"], parent, r["object"])
        observed = issues(parent, step)
        fresh = [issue for issue in observed if issue not in seen[owner]]
        seen[owner].update(observed)
        case.update(observed=len(observed), fresh=len(fresh), source_evidence=step["reference_sha256"],
                    subject_sha256=sha256(build.encode(fresh)).hexdigest())
        if not fresh:
            case.update(state="already_observed" if observed else "no_issue")
            continue
        when = inbox(r,fresh)
        case.update(due=when.isoformat()+"Z")
        if when.date()>=STOP:
            case.update(state="pending_at_end")
            continue
        agenda = (owner,build.encode(r["params"]),when.date())
        if agenda in opened:
            case.update(state="combined", linked_to=opened[agenda])
            continue
        new = formulate(r,case["due"])
        require(r["at"]<new["at"] and new["steps"][1]!=parent, "invalid request")
        opened[agenda] = r["id"]
        case.update(state="issued", request_id=new["id"])
        requested.append(new)
    requested.sort(key=lambda x:(x["at"],x["id"]))
    require(len({r["id"] for r in requested})==len(requested)==len(opened), "duplicate assignment")
    return requested,cases


def stage():
    old = base()
    req, cases = plan(original(), assignments())
    prior = old["counts"]["combined"]["intents"]
    require(Counter(c["parent"] for c in cases) == {k:prior[k] for k in PATHS}, "missing eligible source")
    PRIVATE.mkdir(exist_ok=True,parents=True)
    lines(PRIVATE/"scheduled.jsonl.gz",req)
    lines(PRIVATE/"cases.jsonl.gz",cases)
    details = dict(version="linked30", old=PIN, users=digest(DESKS), program=digest(Path(__file__)),
                   requests=len(req), by_tool=Counter(r["intent"] for r in req),
                   by_domain=Counter(r["scope"] for r in req), cases=len(cases),
                   decisions=Counter(c["state"] for c in cases),
                   hashes={k:digest(PRIVATE/k) for k in ("scheduled.jsonl.gz","cases.jsonl.gz")})
    pin(PRIVATE/"plan.json",build.encode(details))
    print(details,flush=True)


if __name__=="__main__":
    stage()
