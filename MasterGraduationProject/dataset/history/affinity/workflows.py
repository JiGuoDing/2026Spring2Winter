"""Run one of nine business workflows from public business slots only.

Same interface as continuity.workflows. No generated traffic, external calls,
or writes to the original release. Each parent remains independently callable.
"""
from contextlib import closing
from datetime import date, datetime
import json

from continuity import pages as earlier_pages, reports as earlier_reports
from affinity import pages, reports
from business.filings.reference import signature
from expanded.wiki import _bind, _digest, _instant, _require
from unified.sec import RECEIPT, RESULTS, SCRIPTS, _bind as filing_bind, _checked

RULES = json.loads(_checked(RESULTS / "filing_business_v1.json", RECEIPT))["report"]["rules"]
PAGE_TOOLS = {child:(module,parent) for module in (earlier_pages,pages)
              for parent,child in module.FOLLOW.items()}
REPORT_TOOLS = {child:(module,parent) for module in (earlier_reports,reports)
                for child,parent in module.PARENTS.items()}
PATHS = {child:(parent,child) for child,(_,parent) in (PAGE_TOOLS | REPORT_TOOLS).items()}
_require(len(PATHS)==9, "Duplicate or missing workflow")


def _page_bounds(child, scope, params, when, tenant):
    _,parent = PAGE_TOOLS[child]
    _require(scope in earlier_pages.WIKI or scope in earlier_pages.EXTRA, "Unknown page list")
    if parent == pages.GAP:
        _require(scope in earlier_pages.WIKI, "No gap evidence for extension lists")
        bind = pages.daily_bind
    else:
        bind = _bind
    clock,bounds = bind(parent,params,when,tenant,RULES)
    if parent != pages.EDIT:
        _require(params["k"] in (10,20) and params.get("min_days",2)==2, "Invalid ranking bounds")
    return clock,bounds


def _reports(child, scope, params, at, tenant):
    module,parent = REPORT_TOOLS[child]
    _require(scope in module.PORTFOLIOS, "Unknown company portfolio")
    filing_bind(parent.split("/")[-1],params,at,tenant)
    if child == earlier_reports.NOTICES:
        _require(params.keys()=={"days"} and params["days"] in (1,7), "Invalid publication horizon")
    elif child == reports.RANK:
        _require(params.keys()=={"k","report_day"} and params["k"] in (5,10)
                 and params["report_day"] in ("2023-12-31","2024-12-31"), "Invalid ranked report slots")
    else:
        _require(not params, "Unexpected filing slots")
    return module.text(child,scope,params,at)


def prepare(child, scope, params, at, tenant):
    """Authorize first. Callers cannot supply report IDs, page lists or earlier results."""
    _require(type(child) is str and child in PATHS and type(tenant) is str and type(at) is str,
             "Expected a known workflow, tenant and dated arrival")
    when = _instant(at)
    domain = "wiki" if child in PAGE_TOOLS else "filings"
    if not any(t==tenant and d==domain and datetime.fromisoformat(lo)<=when<datetime.fromisoformat(hi)
               for t,d,lo,hi in RULES):
        raise PermissionError("Inactive tenant scope")
    _require(type(scope) is str and type(params) is dict, "Expected object name and business parameters")
    parent = PATHS[child][0]
    if domain=="wiki":
        _,bounds = _page_bounds(child,scope,params,when,tenant)
        text = PAGE_TOOLS[child][0].text(parent,scope,bounds)
    else:
        text = _reports(child,scope,params,at,tenant)
    _require(set(text)=={"zh","en"} and all(s.strip() for s in text.values()),"Missing question")
    return dict(parent=parent,detail=child,scope=scope,domain=domain,text=text)


def _run_pages(plan, params, at, tenant):
    child,scope = plan["detail"],plan["scope"]
    module,parent = PAGE_TOOLS[child]
    clock,bounds = _page_bounds(child,scope,params,_instant(at),tenant)
    inputs = module.Inputs()
    with closing(module.Backend(inputs,scope)) as backend:
        out = backend.execute(parent,params,at,tenant)
    # Both executors have independently recomputed all SQL rows. Check
    # the dependency explicitly, including exact ordering and repeated IDs.
    first,second = out["rows"],out["values"]
    _require((out["parent"],out["detail"],out["scope"])==(parent,child,scope)
             and out["scope_sha256"]==_digest(inputs.groups[scope])
             and out["snapshot"]==f"daily/{scope}/{clock.date()}" and out["bounds"]==bounds
             and out["bindings"]==module.detail_args(parent,bounds,first), "Page input mismatch")
    _require(out["status"]==("verified" if first else "empty_parent_skipped")
             and out["sql_calls"]==1+bool(first) and len(first)==len(second)
             and all(v[:2]==[i,r[0]] for i,(r,v) in enumerate(zip(first,second),1)),
             "Lost or reordered page evidence")
    return dict(**plan,first=first,second=second,snapshot=out["snapshot"],
                sql_calls=out["sql_calls"],status=out["status"])


def _typed(kind,value):
    if value is not None and kind=="TIMESTAMP":
        _require(value.endswith("Z"),"Expected UTC")
        return datetime.fromisoformat(value[:-1])
    if value is not None and kind=="DATE":
        return date.fromisoformat(value)
    return value


def _run_reports(plan, params, at, tenant):
    child,scope = plan["detail"],plan["scope"]
    module,parent = REPORT_TOOLS[child]
    args = dict(params,portfolio=scope)
    with closing(module.Backend(portable_dir=SCRIPTS/"portable_staging")) as backend:
        # A parent has no prior. The detail adapter recomputes the ordered
        # parent from authorized facts before taking any keys from its receipt.
        root = backend.execute(parent,args,at,tenant)
        _require(root["verified"] is True and root["sql_calls"]==1
                 and root["status"]==("ok" if root["rows"] else "empty"), "Unverified parent")
        detail = backend.execute(child,args,at,tenant,prior=root)
    _require(detail["verified"] is True and detail["source_tool"]==parent
             and detail["source_rows_sha256"]==root["reference_sha256"]
             and root["portfolio"]==detail["portfolio"]==scope
             and root["portfolio_sha256"]==detail["portfolio_sha256"]
             and root["snapshot"]==detail["snapshot"]
             and detail["sql_sha256"]==module.SQL_HASHES[child]
             and detail["scoped_sql_sha256"]==(module.SQL_HASHES if scope=="all"
                                               else module.SCOPED_HASHES)[child], "Mismatched filing evidence")
    keys = module._keys(child,root["rows"])
    _require(detail["bindings"]==dict(clock=at,tenant=tenant,**{module.KEYS[child]:keys}),
             "Unexpected filing detail keys")
    if keys:
        typed = [[_typed(t,v) for t,v in zip(module.TYPES[child],row,strict=True)] for row in detail["rows"]]
        _require(detail["sql_calls"]==1 and detail["status"]=="ok" and detail["columns"]==module.COLUMNS[child]
                 and signature(typed)==detail["reference_sha256"]
                 and {r[0] for r in typed}==set(range(1,len(keys)+1)), "Lost filing evidence")
    else:
        _require(detail["sql_calls"]==0 and detail["status"]=="skipped" and not detail["rows"],
                 "Expected a skipped follow-up")
    return dict(**plan,first=root["rows"],second=detail["rows"],snapshot=root["snapshot"],
                sql_calls=root["sql_calls"]+detail["sql_calls"],status=detail["status"])


def execute(child, scope, params, at, tenant):
    """Return the two verified tables, snapshot, SQL count and terminal status."""
    plan = prepare(child,scope,params,at,tenant)
    dispatch = _run_pages if plan["domain"]=="wiki" else _run_reports
    return dispatch(plan,params,at,tenant)
