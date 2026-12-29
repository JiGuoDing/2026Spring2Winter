"""One public, bilingual entry for declared goals. No follow-ups inferred from traffic."""
from contextlib import closing
from datetime import datetime

from expanded.wiki import _instant, _require
from affinity.workflows import RULES
from relations import workflows as prior
from longscan import trend, web, reports

NEW = {web.WEB:(web.WEB,),web.CHANNEL:(web.WEB,web.CHANNEL),web.EDIT:(web.WEB,web.EDIT),
       trend.RANK:(trend.RANK,),trend.REVIEW:(trend.RANK,trend.REVIEW),
       reports.COMPARATIVE:(reports.PARENTS[reports.COMPARATIVE],reports.COMPARATIVE)}
PATHS = {**prior.PATHS,**NEW}
_require(len(PATHS)==19 and sum(len(p)==2 for p in PATHS.values())==17,"Workflow registration")


def prepare(goal,scope,params,at,tenant):
    _require(type(goal) is str and goal in PATHS,"Invalid business goal")
    if goal in prior.PATHS:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str and type(params) is dict,"Public slots")
    when = _instant(at)
    domain = "filings" if goal in reports.TOOLS else "wiki"
    if domain=="filings":
        if not any(t==tenant and d==domain and datetime.fromisoformat(a)<=when<datetime.fromisoformat(b)
                   for t,d,a,b in RULES):
            raise PermissionError("Inactive filing permission")
        _require(not params and scope in reports.PORTFOLIOS,"Unexpected filing scope or identifiers")
        reports._bind("latest_report",params,at,tenant)
        text = reports.text(goal,scope,params,at)
    else:
        module = trend if goal in trend.TOOLS else web
        text = module.text(goal,params,at,tenant,scope)
    _require(set(text)=={"zh","en"} and all(v.strip() for v in text.values()),"Missing question")
    path = PATHS[goal]
    return dict(parent=path[0],detail=goal if len(path)>1 else None,scope=scope,domain=domain,text=text)


def request(goal,scope,params,at,tenant,language):
    _require(language in ("zh","en"),"Unsupported language")
    plan = prepare(goal,scope,params,at,tenant)
    mode = "weekly" if goal in web.COLUMNS else ("daily" if plan["domain"]=="wiki" else "filings")
    return (dict(at=at,tenant=tenant,text=plan["text"][language],language=language),
            dict(scope=plan["domain"],object=scope,intent=goal,params=params.copy(),steps=list(PATHS[goal]),mode=mode))


def execute(goal,scope,params,at,tenant):
    plan = prepare(goal,scope,params,at,tenant)
    if goal in prior.PATHS:
        return prior.execute(goal,scope,params,at,tenant)
    if goal in web.COLUMNS:
        result = web.execute(goal,params,at,tenant,scope)
    elif goal in trend.TOOLS:
        with closing(trend.Backend()) as engine:
            result = engine.execute(goal,params,at,tenant,scope)
    else:
        args = dict(portfolio=scope)
        with closing(reports.Backend()) as engine:
            parent = engine.execute(plan["parent"],args,at,tenant)
            _require(parent["verified"] and parent["status"] in ("ok","empty"),"Unverified filing list")
            child = engine.execute(goal,args,at,tenant,prior=parent)
        keys = reports._keys(goal,parent["rows"])
        _require(child["verified"] and child["source_rows_sha256"]==parent["reference_sha256"]
                 and child["portfolio_sha256"]==parent["portfolio_sha256"]
                 and child["snapshot"]==parent["snapshot"] and child["sql_calls"]==int(bool(keys))
                 and child["status"]==("ok" if keys else "skipped")
                 and len(child["rows"])==len(keys),"Filing evidence mismatch")
        result = dict(first=parent["rows"],second=child["rows"],snapshot=parent["snapshot"],
                      sql_calls=1+child["sql_calls"],status=child["status"],verified=True,
                      first_ns=round(1e6*parent["sql_ms"]),second_ns=round(1e6*child["sql_ms"]))
    return {**plan,**result}
