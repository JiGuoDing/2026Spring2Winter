"""Two explicit requests for outcomes of previous rankings. No automatic follow-up."""
from datetime import datetime, timedelta

from affinity.workflows import RULES
from business.filings.reference import signature
from continuation import finance, wiki
from duties import workflows as prior
from expanded.wiki import _bind, _digest, _instant, _require, _wire

SERVICES = {finance.TOOL:finance, wiki.TOOL:wiki}
NEW = {name:(module.PARENT,name) for name,module in SERVICES.items()}
PATHS = {**prior.PATHS, **NEW}
_require(len(PATHS)==37 and sum(len(seq)==2 for seq in PATHS.values())==32, "Catalog collision")


def service(goal, params):
    _require(type(goal) is str and goal in PATHS and type(params) is dict, "Unknown goal or parameters")
    return SERVICES.get(goal, prior)


def _authorize(domain, tenant, when):
    if not any(t==tenant and d==domain and datetime.fromisoformat(lo)<=when<datetime.fromisoformat(hi)
               for t,d,lo,hi in RULES):
        raise PermissionError("Inactive tenant scope")


def _cutoffs(when):
    day = when.replace(hour=0,minute=0,second=0,microsecond=0)
    return day-timedelta(days=1), day


def prepare(goal, scope, params, at, tenant):
    module = service(goal,params)
    if module is prior:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str, "Invalid argument types")
    domain = "filings" if module is finance else "wiki"
    when = _instant(at)
    _authorize(domain,tenant,when)
    words = module.text(goal,scope,params,at)
    if module is wiki:
        for cutoff in _cutoffs(when):
            _authorize(domain,tenant,cutoff)
    _require(set(words)=={"zh","en"} and all(v.strip() for v in words.values()), "Bilingual contract")
    return dict(parent=module.PARENT, detail=goal, domain=domain, scope=scope, text=words)


def request(goal, scope, params, at, tenant, language):
    if service(goal,params) is prior:
        return prior.request(goal,scope,params,at,tenant,language)
    _require(language in ("zh","en"), "Language")
    plan = prepare(goal,scope,params,at,tenant)
    public = dict(at=at, tenant=tenant, text=plan["text"][language], language=language)
    binding = dict(scope=plan["domain"], object=scope, intent=goal, params=params.copy(),
                   steps=list(PATHS[goal]), mode="daily" if plan["domain"]=="wiki" else "filings")
    return public, binding


def _finance_receipt(steps, scope, params, at, tenant):
    parent = steps[0]
    expected = dict(clock=at, tenant=tenant, **params)
    _require(parent["portfolio"]==scope and parent["bindings"]==expected and
             parent["columns"]==finance.PARENT_COLUMNS and
             parent["snapshot"].startswith("filings-v2/"+at[:10]+"/") and
             parent["reference_sha256"]==signature(parent["rows"]), "Wrong portfolio, time or parent")
    if len(steps)==1:
        return
    child = steps[1]
    keys = [r[:2] for r in parent["rows"]]
    _require(child["source_tool"]==finance.PARENT and child["source_rows_sha256"]==parent["reference_sha256"]
             and child["portfolio"]==scope and child["portfolio_sha256"]==parent["portfolio_sha256"]
             and child["snapshot"]==parent["snapshot"] and child["reference_sha256"]==signature(child["rows"])
             and child["bindings"]==dict(expected,reports=keys,next_day=str(finance.NEXT))
             and [r[:3] for r in child["rows"]]==[[i,*key] for i,key in enumerate(keys,1)],
             "Wrong company, filing, rank or snapshot")


def _wiki_receipt(steps, scope, params, at, tenant):
    old = steps[0]
    for step, cutoff, goal in zip(steps,_cutoffs(_instant(at)),NEW[wiki.TOOL]):
        clock, bindings = _bind(wiki.PARENT,params,cutoff,tenant,RULES)
        if goal==wiki.TOOL:
            bindings.update(page_ids=[r[0] for r in old["rows"]],old_deltas=[r[3] for r in old["rows"]])
        _require(step["tool"]==goal and step["as_of"]==_wire(clock) and step["bindings"]==bindings
                 and step["snapshot"]==f"daily/{scope}/{clock.date()}" and step["scope"]==scope
                 and step["origin_tenant"]==tenant and step["reference_sha256"]==_digest(step["rows"]),
                 "Wrong date, scope, page query or result")
    if len(steps)==1:
        return
    new = steps[1]
    _require(new["source_tool"]==wiki.PARENT and new["scope_sha256"]==old["scope_sha256"]
             and new["source_snapshot"]==old["snapshot"] and new["source_rows_sha256"]==old["reference_sha256"]
             and [r[:3] for r in new["rows"]]==[[i,p[0],p[3]] for i,p in enumerate(old["rows"],1)],
             "Different page, old gain or rank")


def execute(goal, scope, params, at, tenant):
    module = service(goal,params)
    if module is prior:
        return prior.execute(goal,scope,params,at,tenant)
    plan = prepare(goal,scope,params,at,tenant)
    steps = module.run(scope,params,at,tenant)
    _require(len(steps) in (1,2) and all(r["verified"] is True and r["sql_calls"]==1 and r["snapshot"]
                                        for r in steps), "Unverified or extra query")
    first = steps[0]["rows"]
    _require(steps[0]["status"]==("ok" if first else "empty") and len(steps)==1+bool(first),
             "Unexpected stop or empty-parent continuation")
    if first:
        _require(steps[1]["status"]=="ok" and steps[1]["columns"]==module.COLUMNS[goal]
                 and steps[1]["sql_sha256"]==module.SQL_HASHES[goal], "Wrong continuation contract")
    validator = _finance_receipt if module is finance else _wiki_receipt
    validator(steps,scope,params,at,tenant)
    return dict(**plan, first=first, second=steps[1]["rows"] if first else [], verified=True,
                status="verified" if first else "empty_parent_skipped", sql_calls=len(steps),
                snapshot=steps[-1]["snapshot"], step_snapshots=[r["snapshot"] for r in steps])
