"""Expose audited business computations without altering the frozen request stream."""
from contextlib import closing
from datetime import datetime

from expanded.wiki import _instant,_require
from affinity.workflows import RULES
from seasonal import workflows as prior
from briefing import after,decline,filings

NEW = {decline.RANK:(decline.RANK,),decline.DETAIL:(decline.RANK,decline.DETAIL),
       after.TOOL:(after.RANK,after.TOOL),
       filings.USABILITY:(filings.PARENTS[filings.USABILITY],filings.USABILITY)}
PATHS = {**prior.PATHS,**NEW}
_require(len(PATHS)==28 and sum(len(seq)==2 for seq in PATHS.values())==23,"Path registry")


def service(goal,params):
    _require(type(goal) is str and goal in PATHS and type(params) is dict,"Bad goal or slots")
    if goal==after.TOOL or (goal==after.RANK and "week_start" in params):
        return after
    if goal in prior.PATHS:
        return prior
    return decline if goal in decline.TOOLS else filings


def prepare(goal,scope,params,at,tenant):
    m = service(goal,params)
    if m is prior:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str,"Scope or time")
    when = _instant(at)
    if m is filings:
        if not any(t==tenant and d=="filings" and datetime.fromisoformat(a)<=when<datetime.fromisoformat(b)
                   for t,d,a,b in RULES):
            raise PermissionError("Inactive filing scope")
        _require(not params and scope in filings.PORTFOLIOS,"Unexpected filing identifiers")
        filings._bind("latest_report",params,at,tenant)
        text = m.text(goal,scope,params,at)
    else:
        text = m.text(goal,params,at,tenant,scope)
    _require(set(text)=={"zh","en"} and all(v.strip() for v in text.values()),"Missing text")
    path = PATHS[goal]
    return dict(parent=path[0],detail=goal if len(path)>1 else None,scope=scope,
                domain="filings" if m is filings else "wiki",text=text)


def request(goal,scope,params,at,tenant,language):
    if service(goal,params) is prior:
        return prior.request(goal,scope,params,at,tenant,language)
    _require(language in ("zh","en"),"Unknown language")
    plan = prepare(goal,scope,params,at,tenant)
    return (dict(at=at,tenant=tenant,text=plan["text"][language],language=language),
            dict(scope=plan["domain"],object=scope,intent=goal,params=params.copy(),steps=list(PATHS[goal]),
                 mode="filings" if plan["domain"]=="filings" else "weekly"))


def financial(goal,plan,scope,at,tenant):
    args = dict(portfolio=scope)
    with closing(filings.Backend()) as engine:
        parent = engine.execute(plan["parent"],args,at,tenant)
        _require(parent["verified"] and parent["status"] in ("ok","empty") and parent["sql_calls"]==1,
                 "Unverified filing parent")
        child = engine.execute(goal,args,at,tenant,prior=parent)
    keys = filings._keys(goal,parent["rows"])
    _require(child["verified"] and child["source_rows_sha256"]==parent["reference_sha256"]
             and child["portfolio_sha256"]==parent["portfolio_sha256"] and child["snapshot"]==parent["snapshot"]
             and child["sql_calls"]==int(bool(keys)) and child["status"]==("ok" if keys else "skipped")
             and len(child["rows"])==len(keys),"Inconsistent filing evidence")
    return dict(first=parent["rows"],second=child["rows"],snapshot=child["snapshot"],
                first_ns=round(1e6*parent["sql_ms"]),second_ns=round(1e6*child["sql_ms"]),
                sql_calls=1+child["sql_calls"],verified=True,status=child["status"])


def execute(goal,scope,params,at,tenant):
    module = service(goal,params)
    if module is prior:
        return prior.execute(goal,scope,params,at,tenant)
    plan = prepare(goal,scope,params,at,tenant)
    if module is filings:
        result = financial(goal,plan,scope,at,tenant)
    else:
        result = module.execute(goal,params,at,tenant,scope)
        rank,detail = result["first"],result["second"]
        _require(result["verified"] and result["sql_calls"]>=len(PATHS[goal]) and len(rank)==20,
                 "Unverified traffic comparison")
        if goal==decline.DETAIL:
            decline.reconcile(rank,detail)
        elif goal==after.TOOL:
            _require(len(rank)==len(detail) and all(r[:3]==[i,*p[:2]] for i,(p,r) in enumerate(zip(rank,detail),1)),
                     "Stale peak order")
        else:
            _require(not detail,"Unexpected follow-up")
    return {**plan,**result}
