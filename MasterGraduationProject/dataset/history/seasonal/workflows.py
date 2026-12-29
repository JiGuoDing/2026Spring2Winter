"""Select declared business goals, including a request for the rank alone."""
from expanded.wiki import _require
from longscan import workflows as prior
from seasonal import peaks,edits,weekdays

NEW = {peaks.RANK:(peaks.RANK,),peaks.HOURS:(peaks.RANK,peaks.HOURS),
       weekdays.TOOL:(peaks.RANK,weekdays.TOOL),edits.RANK:(edits.RANK,),
       edits.REVIEW:(edits.RANK,edits.REVIEW)}
PATHS = {**prior.PATHS,**NEW}
_require(len(PATHS)==24 and sum(len(s)==2 for s in PATHS.values())==20,"Incomplete business coverage")


def service(goal):
    _require(type(goal) is str and goal in PATHS,"Unknown business goal")
    if goal in prior.PATHS:
        return prior
    if goal in edits.TOOLS:
        return edits
    return weekdays if goal==weekdays.TOOL else peaks


def prepare(goal,scope,params,at,tenant):
    module = service(goal)
    if module is prior:
        return prior.prepare(goal,scope,params,at,tenant)
    _require(type(scope) is type(at) is type(tenant) is str and type(params) is dict,"Public slots")
    text = module.text(goal,params,at,tenant,scope)
    _require(set(text)=={"zh","en"} and all(s.strip() for s in text.values()),"Missing wording")
    path = PATHS[goal]
    return dict(parent=path[0],detail=goal if len(path)>1 else None,scope=scope,domain="wiki",text=text)


def request(goal,scope,params,at,tenant,language):
    module = service(goal)
    if module is prior:
        return prior.request(goal,scope,params,at,tenant,language)
    _require(language in ("zh","en"),"Unsupported language")
    plan = prepare(goal,scope,params,at,tenant)
    return (dict(at=at,tenant=tenant,text=plan["text"][language],language=language),
            dict(scope="wiki",object=scope,intent=goal,params=params.copy(),steps=list(PATHS[goal]),
                 mode="monthly" if module is edits else "weekly"))


def execute(goal,scope,params,at,tenant):
    module = service(goal)
    if module is prior:
        return prior.execute(goal,scope,params,at,tenant)
    plan = prepare(goal,scope,params,at,tenant)
    result = module.execute(goal,params,at,tenant,scope)
    rank,detail = result["first"],result["second"]
    _require(result["verified"] and result["sql_calls"]>=len(NEW[goal]) and len(rank)==20,
             "Unknown or incomplete ranking")
    if plan["detail"]:
        _require(len(detail)==len(rank) and all(r[:2]==[i,p[0]] for i,(p,r) in enumerate(zip(rank,detail),1)),
                 "Different parent or order")
    else:
        _require(not detail,"Unexpected follow-up")
    return {**plan,**result}
