"""Expose the peer comparison only when requested. Keep prior execution contracts intact."""
from followup import workflows as prior
from duties.wiki import peers
from expanded.wiki import _require,_instant

NEW={peers.TOOL:(peers.RANK,peers.TOOL)}
PATHS={**prior.PATHS,**NEW}
_require(len(PATHS)==35 and sum(len(p)==2 for p in PATHS.values())==30,"Registry mismatch")


def service(goal,params):
    _require(type(goal) is str and goal in PATHS and type(params) is dict,"Unknown request")
    return peers if goal==peers.TOOL else prior


def prepare(goal,scope,params,at,tenant):
    if service(goal,params) is prior:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str,"Arguments")
    text=peers.text(goal,params,at,tenant,scope)
    return dict(parent=peers.RANK,detail=goal,scope=scope,domain="wiki",text=text)


def request(goal,scope,params,at,tenant,language):
    if service(goal,params) is prior:
        return prior.request(goal,scope,params,at,tenant,language)
    _require(language in ("zh","en"),"Language")
    plan=prepare(goal,scope,params,at,tenant)
    return (dict(at=at,tenant=tenant,text=plan["text"][language],language=language),
            dict(scope=plan["domain"],object=scope,intent=goal,params=params.copy(),steps=list(PATHS[goal]),mode="weekly"))


def execute(goal,scope,params,at,tenant):
    if service(goal,params) is prior:
        return prior.execute(goal,scope,params,at,tenant)
    plan=prepare(goal,scope,params,at,tenant)
    result=peers.execute(goal,params,at,tenant,scope)
    rank=result["first"]
    _require(result["verified"] and result["detail_asof"]<=str(_instant(at).date()),"Unverified or premature")
    if not rank:
        _require(result["status"]=="empty_parent_skipped" and not result.get("second") and
                 result["sql_calls"]==1,"Unexpected empty response")
    else:
        detail=result["second"]
        _require(len(rank)==len(detail)==20 and result["sql_calls"]==2 and
             all(r[:3]==[i,*p[:2]] for i,(r,p) in enumerate(zip(detail,rank),1)),"Different peak date or rank")
    return {**plan,**result}
