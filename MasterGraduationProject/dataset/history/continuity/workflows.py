"""Single entry point for the five additional business workflows, outside the frozen v5 stream."""
from contextlib import closing
from datetime import datetime
from continuity import pages,reports
from expanded.wiki import _instant,_bind
from unified.replay import RULES,require

PATHS={**{child:(parent,child) for parent,child in pages.FOLLOW.items()},
       **{child:(parent,child) for child,parent in reports.PARENTS.items()}}

def prepare(child,scope,params,at,tenant):
    parent,_=PATHS[child]
    when=_instant(at)
    domain="filings" if parent.startswith("filings/") else "wiki"
    if not any(t==tenant and d==domain and datetime.fromisoformat(lo)<=when<datetime.fromisoformat(hi)
               for t,d,lo,hi in RULES):
        raise PermissionError("Inactive tenant scope")
    if domain=="wiki":
        _,bounds=_bind(parent,params,when,tenant,RULES)
        require(params["k"] in (10,20) and params.get("min_days",2)==2,"unsupported page ranking")
        text=pages.text(parent,scope,bounds)
    else:
        require(params in ([{"days":1},{"days":7}] if child==reports.NOTICES else [{}]),"unexpected filing slots")
        text=reports.text(child,scope,params,at)
    return dict(parent=parent,detail=child,scope=scope,domain=domain,text=text)

def execute(child,scope,params,at,tenant):
    plan=prepare(child,scope,params,at,tenant)
    parent=plan["parent"]
    if plan["domain"]=="wiki":
        with closing(pages.Backend(pages.Inputs(),scope)) as backend:
            outcome=backend.execute(parent,params,at,tenant)
        return dict(**plan,first=outcome["rows"],second=outcome["values"],snapshot=outcome["snapshot"],
                    sql_calls=outcome["sql_calls"],status=outcome["status"])
    args=dict(params,portfolio=scope)
    with closing(reports.Backend()) as backend:
        root=backend.execute(parent,args,at,tenant)
        follow=backend.execute(child,args,at,tenant,root)
    require(root["verified"] and follow["verified"] and root["snapshot"]==follow["snapshot"],"snapshot mismatch")
    return dict(**plan,first=root["rows"],second=follow["rows"],snapshot=root["snapshot"],
                sql_calls=root["sql_calls"]+follow["sql_calls"],status=follow["status"])
