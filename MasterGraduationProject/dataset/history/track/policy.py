"""Open review tasks from delivered tables, not from future rankings or cache traces."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
from continuation import workflows as w
from expanded.scopes import WIKI
from unified.generate import canon
from unified.replay import require

DAY=timedelta(days=1)
START=date(2025,2,1)
STOP=date(2025,3,1)
PAGES=("growth_calendar","growth_streak_detail")
COMPANIES=("filings/capital_ratios","filings/capital_change")
DUTY={
    "wiki":"Check the original list once on the next published day after a page-day or streak review.",
    "filings":"Check the original cohort once when a 2024 year-end filing for a ranked issuer next becomes visible.",
}
SETTINGS=dict(starts=str(START),stop_exclusive=str(STOP),zone="UTC",duties=DUTY,
              wiki_intents=list(PAGES),filing_intents=list(COMPANIES),no_resend=True,
              arrival="Morning inbox in 08 UTC hour, individual deterministic release-specific second.",
              case="One pending task per tenant, user, cohort, rank parameters and ordered source evidence.",
              cutoff="An open task at 1 March is recorded, not completed or moved into March.",
              origins="Constructed responsibilities assigned by the requested deliverable. Not inferred user choices.",
              use_receipts="Only successful nonempty earlier detailed requests. No later rank, latency or cache signals.")

def active(tenant,scope,instant):
    return any(t==tenant and d==scope and datetime.fromisoformat(lo)<=instant<datetime.fromisoformat(hi)
               for t,d,lo,hi in w.RULES)

def moment(day,source):
    seed="track29/"+source["user"]+"/"+source["id"]
    seconds=int.from_bytes(sha256(seed.encode()).digest()[:8],"big")%3600
    return datetime.combine(day,datetime.min.time())+timedelta(hours=8,seconds=seconds)

def permitted_source(r,trace):
    if r["steps"][0] not in (w.wiki.PARENT,w.finance.PARENT):return None
    require(r["id"]==trace["id"] and r["at"]==trace["at"],"source alignment")
    first=trace["steps"][0]
    require(first["tool"]==r["steps"][0] and first["verified"],"invalid first table")
    if r["action"]=="resend":return "resend"
    if r["intent"] not in PAGES+COMPANIES:return "no_tracking_duty"
    if first["status"]=="denied":
        require(first["sql_calls"]==0 and not first["rows"],"denied disclosure")
        return "source_denied"
    if not first["rows"]:return "empty_board"
    require(first["status"]==trace["status"]=="ok" and len(trace["steps"])==2 and
            trace["steps"][1]["verified"] and trace["steps"][1]["status"]=="ok","undelivered detail")
    if r["intent"] in PAGES:
        require(r["scope"]=="wiki" and first["tool"]==w.wiki.PARENT,"page binding")
        if r["object"] not in WIKI:return "outside_rolling_catalog"
    else:
        require(r["scope"]=="filings" and first["tool"]==w.finance.PARENT,"filing binding")
        if r["params"]["report_day"]!="2023-12-31":return "outside_period_pair"
    return "open"

def task_key(r,first):
    return (r["tenant"],r["user"],r["scope"],r["object"],canon(r["params"]),
            first["reference_sha256"],r["at"][:10] if r["scope"]=="wiki" else None)

def request(day,r):
    at=moment(day,r).isoformat()+"Z"
    require(r["at"]<at and day<STOP,"noncausal review")
    goal=w.wiki.TOOL if r["scope"]=="wiki" else w.finance.TOOL
    public,binding=w.request(goal,r["object"],r["params"],at,r["tenant"],r["language"])
    # The UTC clock travels with the request, so an otherwise identical question
    # does not get a new textual identity merely because of its timestamp.
    text=public["text"]
    for pattern,replacement in [(f"在 {at}，请复查","请复查"),(f"截至 {at}，","截至提问时，"),
                                (f"As of {at}, review","Review"),(f"As of {at}, consider","As of now, consider")]:
        if text.startswith(pattern):
            text=replacement+text[len(pattern):]
            break
    require(at not in text,"unrecognized clock phrase")
    session=f"{day}_{r['user']}_review_{r['id']}"
    return dict(public,**binding,text=text,id=session+"-0",session=session,parent=None,
                user=r["user"],topic=r["topic"],action="scheduled_review",case_source=r["id"],
                object_reason="previous_rank",source="constructed_from_visible_observation",
                deliverable="track_original_rank")

def plan(stream,disclosures,traffic):
    """Read source pairs in timestamp order. Disclosures use only that day's new arrivals."""
    cases=[];pending={};observed={};added=[];sources={};day=START
    for earlier in sorted(t for t in disclosures if t<START):
        for cik,e in disclosures[earlier].items():
            require(e["ready"]==str(earlier)+"T00:00:00Z" and cik not in observed,"opening disclosure")
            observed[cik]=e
    last=None
    def tick(today):
        now=datetime.combine(today,datetime.min.time())
        updates=disclosures.get(today,{})
        require(all(datetime.fromisoformat(e["ready"][:-1])==now for e in updates.values()),"early filing")
        require(not observed.keys() & updates.keys(),"repeated filing event")
        observed.update(updates)
        for key,(r,first,case) in list(pending.items()):
            if not active(r["tenant"],r["scope"],now):
                case.update(state="access_expired",stop=now.isoformat()+"Z")
                del pending[key]
                continue
            if r["scope"]=="wiki":
                require(today==date.fromisoformat(r["at"][:10])+DAY,"skipped next daily release")
                release=traffic[today]
                require(release["ready"]==now.isoformat()+"Z" and
                        release["stat_day"]==str(today-2*DAY),"unavailable daily data")
                event=release
            else:
                new=[updates[row[0]] for row in first["rows"] if row[0] in updates]
                if not new:continue
                event=dict(ready=now.isoformat()+"Z",new_filings=new)
            when=moment(today,r)
            if not active(r["tenant"],r["scope"],when):
                case.update(state="access_expired",stop=when.isoformat()+"Z")
            else:
                child=request(today,r)
                require(r["at"]<event["ready"]<=child["at"],"future trigger")
                case.update(state="requested",trigger=event,request_id=child["id"],at=child["at"])
                added.append(child);sources[r["id"]]=first
            del pending[key]

    tick(day)
    for r,t in stream:
        pos=r["at"],r["id"]
        require((last is None or last<pos) and r["at"].startswith("2025-02-") and
                r["at"].endswith("Z"),"order or range")
        last=pos
        while day<date.fromisoformat(r["at"][:10]):
            day+=DAY;tick(day)
        state=permitted_source(r,t)
        if state is None:continue
        case=dict(source=r["id"],source_at=r["at"],scope=r["scope"],intent=r["intent"],state=state)
        cases.append(case)
        if state!="open":continue
        first=t["steps"][0]
        case.update(board=first["reference_sha256"],size=len(first["rows"]))
        if r["scope"]=="filings" and all(row[0] in observed for row in first["rows"]):
            case.update(state="all_already_visible")
            continue
        key=task_key(r,first)
        if key in pending:
            case.update(state="same_open_task",linked_to=pending[key][0]["id"])
            continue
        pending[key]=(r,first,case)
    while day+DAY<STOP:
        day+=DAY;tick(day)
    for _,_,case in pending.values():case.update(state="open_at_stop",stop=str(STOP)+"T00:00:00Z")
    require(len(sources)==len(added)==sum(r["state"]=="requested" for r in cases),"lost task")
    return sorted(added,key=lambda x:(x["at"],x["id"])),cases,sources
