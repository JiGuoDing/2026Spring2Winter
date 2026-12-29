"""Resolve a declared business goal before any data access.

A request for the parent alone still uses the original single-query route.
These routes apply only to an explicit request for both deliverables.
"""
from contextlib import closing
from datetime import datetime

from affinity import workflows as prior
from business.filings.reference import signature
from expanded.wiki import _digest, _instant, _require
from relations import pages, reports
from unified.sec import SCRIPTS, _bind as bind_report

PATHS = {**prior.PATHS, **{c:(p,c) for p,c in pages.FOLLOW.items()},
         **{c:(p,c) for c,p in reports.PARENTS.items()}}
BY_PARENT = {p:c for p,c in PATHS.values()}
_require(len(PATHS)==len(BY_PARENT)==13, "Missing or ambiguous route")


def prepare(child, scope, params, at, tenant):
    """Only public scope, business parameters, arrival and identity are accepted."""
    _require(type(child) is str and child in PATHS, "Unknown business goal")
    if child in prior.PATHS:
        return prior.prepare(child,scope,params,at,tenant)
    _require(type(tenant) is str and type(at) is str and type(params) is dict
             and type(scope) is str, "Invalid request slots")
    when = _instant(at)
    parent = PATHS[child][0]
    domain = "wiki" if child in pages.TOOLS else "filings"
    if not any(t==tenant and d==domain and datetime.fromisoformat(lo)<=when<datetime.fromisoformat(hi)
               for t,d,lo,hi in prior.RULES):
        raise PermissionError("Inactive tenant scope")
    if domain=="wiki":
        _,bounds = pages.bindings(parent,params,when,tenant,prior.RULES)
        text = pages.text(parent,scope,bounds)
    else:
        _require(scope in reports.PORTFOLIOS and not params, "Unexpected portfolio or parameters")
        bind_report(parent.split("/")[-1],params,at,tenant)
        text = reports.text(child,scope,params,at)
    _require(set(text)=={"zh","en"} and all(v.strip() for v in text.values()), "Missing question")
    return dict(parent=parent,detail=child,scope=scope,domain=domain,text=text)


def request(child, scope, params, at, tenant, language):
    """Return public wording and separate deterministic routing metadata, without labels."""
    _require(language in ("zh","en"), "Unknown request language")
    plan = prepare(child,scope,params,at,tenant)
    public = dict(at=at,tenant=tenant,language=language,text=plan["text"][language])
    route = dict(scope=plan["domain"],object=scope,intent=child,params=params.copy(),
                 steps=list(PATHS[child]),mode="daily" if plan["domain"]=="wiki" else "filings")
    return public,route


def _pages(plan, params, at, tenant):
    parent,child,scope = plan["parent"],plan["detail"],plan["scope"]
    clock,bounds = pages.bindings(parent,params,_instant(at),tenant,prior.RULES)
    inputs = pages.Inputs()
    with closing(pages.Backend(inputs,scope)) as backend:
        out = backend.execute(parent,params,at,tenant)
    first,second = out["rows"],out["values"]
    args = pages.detail_args(parent,bounds,first)
    _require((out["parent"],out["detail"],out["scope"])==(parent,child,scope)
             and out["scope_sha256"]==_digest(inputs.groups[scope])
             and out["snapshot"]==f"daily/{scope}/{clock.date()}" and out["bounds"]==bounds
             and out["bindings"]==args, "Invalid page context")
    status = "verified" if args else ("no_selected_keys" if first else "empty_parent_skipped")
    ids = args["page_ids"] if args else []
    _require(out["status"]==status and out["sql_calls"]==1+bool(ids)
             and len(ids)==len(second), "Missing follow-up or unexpected SQL")
    for i,(pid,row) in enumerate(zip(ids,second,strict=True)):
        _require(row[:2]==[i+1,pid], "Page position mismatch")
        if parent==pages.CITATION:
            _require(row[2].removesuffix("Z")==args["moments"][i] and row[3]==args["directions"][i],
                     "Wrong citation transition")
        else:
            _require(row[2:4]==first[i][1:3], "Changed peak-day counts")
    return dict(**plan,first=first,second=second,snapshot=out["snapshot"],
                sql_calls=out["sql_calls"],status=status)


def _reports(plan, at, tenant):
    parent,child,scope = plan["parent"],plan["detail"],plan["scope"]
    args = dict(portfolio=scope)
    with closing(reports.Backend(portable_dir=SCRIPTS/"portable_staging")) as backend:
        root = backend.execute(parent,args,at,tenant)
        _require(root["verified"] is True and root["sql_calls"]==1
                 and root["status"]==("ok" if root["rows"] else "empty"), "Unverified first table")
        detail = backend.execute(child,args,at,tenant,prior=root)
    keys = reports._keys(child,root["rows"])
    hashes = reports.SQL_HASHES if scope=="all" else reports.SCOPED_HASHES
    _require(detail["verified"] is True and detail["source_tool"]==parent
             and detail["source_rows_sha256"]==root["reference_sha256"]
             and root["portfolio"]==detail["portfolio"]==scope
             and root["portfolio_sha256"]==detail["portfolio_sha256"]
             and root["snapshot"]==detail["snapshot"]
             and detail["sql_sha256"]==reports.SQL_HASHES[child]
             and detail["scoped_sql_sha256"]==hashes[child]
             and detail["bindings"]==dict(clock=at,tenant=tenant,**{reports.KEYS[child]:keys}),
             "Mismatched filing evidence")
    rows = detail["rows"]
    _require(len(rows)==len(keys) and detail["sql_calls"]==int(bool(keys))
             and detail["status"]==("ok" if keys else "skipped"), "Incomplete filing follow-up")
    if keys:
        typed = [[prior._typed(t,v) for t,v in zip(reports.TYPES[child],r,strict=True)] for r in rows]
        _require(detail["columns"]==reports.COLUMNS[child] and signature(typed)==detail["reference_sha256"]
                 and all(r[:2]==[i,k[0]] for i,(k,r) in enumerate(zip(keys,rows),1)),
                 "Changed filing result or order")
    return dict(**plan,first=root["rows"],second=rows,snapshot=root["snapshot"],
                sql_calls=1+detail["sql_calls"],status=detail["status"])


def execute(child, scope, params, at, tenant):
    """Execute and check both tables, or stop at an empty first table or selection."""
    if type(child) is str and child in prior.PATHS:
        return prior.execute(child,scope,params,at,tenant)
    plan = prepare(child,scope,params,at,tenant)
    if plan["domain"]=="wiki":
        return _pages(plan,params,at,tenant)
    return _reports(plan,at,tenant)
