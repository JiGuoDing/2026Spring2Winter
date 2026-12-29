"""Add conditional analysis capabilities, without generating any demand."""
from revisit import workflows as prior
from followup import decline as loss,peak_context as peak
from expanded.wiki import _require,_instant

NEW = {loss.CHANNEL:(loss.RANK,loss.CHANNEL),loss.FORTNIGHT:(loss.RANK,loss.FORTNIGHT),peak.TOOL:(peak.RANK,peak.TOOL)}
PATHS = {**prior.PATHS,**NEW}
_require(len(PATHS)==34 and sum(len(p)==2 for p in PATHS.values())==29,"Path registry")


def service(goal,params):
    _require(type(goal) is str and goal in PATHS and type(params) is dict,"Unknown request")
    if goal==peak.TOOL:
        return peak
    if goal in NEW:
        return loss
    return prior


def prepare(goal,scope,params,at,tenant):
    module = service(goal,params)
    if module is prior:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str,"Arguments")
    text = module.text(goal,params,at,tenant,scope)
    return dict(parent=PATHS[goal][0],detail=goal if goal in NEW else None,scope=scope,domain="wiki",text=text)


def request(goal,scope,params,at,tenant,language):
    if service(goal,params) is prior:
        return prior.request(goal,scope,params,at,tenant,language)
    _require(language in ("zh","en"),"Language")
    plan = prepare(goal,scope,params,at,tenant)
    return (dict(at=at,tenant=tenant,text=plan["text"][language],language=language),
            dict(scope=plan["domain"],object=scope,intent=goal,params=params.copy(),steps=list(PATHS[goal]),mode="weekly"))


def execute(goal,scope,params,at,tenant):
    module = service(goal,params)
    if module is prior:
        return prior.execute(goal,scope,params,at,tenant)
    plan = prepare(goal,scope,params,at,tenant)
    result = module.execute(goal,params,at,tenant,scope)
    rank,detail = result["first"],result["second"]
    _require(result["verified"] and len(rank)==20 and result["sql_calls"]>=len(PATHS[goal]),"Unverified rank")
    _require(result["detail_asof"]<=str(_instant(at).date()),"Unavailable detail")
    if goal==loss.CHANNEL:
        _require(len(detail)==40 and all(r[:3]==[i//2+1,rank[i//2][0],("desktop","mobile-web")[i%2]]
                                          for i,r in enumerate(detail)),"Channel order")
    else:
        _require(len(rank)==len(detail) and all(r[:2]==[i,p[0]] for i,(p,r) in enumerate(zip(rank,detail),1)),
                 "Unexpected follow-up")
        _require(module is not peak or all(r[2]==p[1] for r,p in zip(detail,rank)),"Different peak date")
    return {**plan,**result}
