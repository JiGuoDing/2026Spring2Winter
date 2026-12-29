"""Track yesterday's growth leaders in today's rolling window, without new caller-supplied IDs."""
from contextlib import closing
from datetime import datetime, date
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from business.catalog.contract import check_rows
from chain.wiki import _verify_leaders
from expanded.scopes import WIKI
from expanded.wiki import Backend as Source, DAY, _bind, _digest, _instant, _require, _wire

PARENT = "growth_top"
TOOL = "wiki_growth_rollforward"
TOOLS = (TOOL,)
PARENTS = {TOOL: PARENT}
PATH = Path(__file__).with_name("growth_rollforward.sql")
SQL = {TOOL: PATH.read_text(encoding="utf8")}
SQL_HASHES = {TOOL: sha256(SQL[TOOL].encode()).hexdigest()}
COLUMNS = {TOOL: ("list_position page_id old_delta dropped_visits crossed_visits added_visits "
                  "delta_change new_delta new_rank eligible_count cutoff_page_id cutoff_delta outcome").split()}
TYPES = {TOOL: ("BIGINT BIGINT HUGEINT BIGINT BIGINT BIGINT HUGEINT HUGEINT BIGINT BIGINT "
                "BIGINT HUGEINT VARCHAR").split()}
SCHEMA = {"outputs": [dict(name=n, sql_name=n, type=t) for n,t in zip(COLUMNS[TOOL], TYPES[TOOL], strict=True)]}


def validate(scope, params, at):
    when = _instant(at)
    _require(when.date() >= date(2025,2,2), "previous day outside the supported month")
    _require(type(scope) is str and scope in WIKI, "unsupported opening page cohort")
    _require(type(params) is dict and params.keys() == {"k","width_days"} and
             type(params["k"]) is int and 0 < params["k"] < 2**31 and
             type(params["width_days"]) is int and params["width_days"] in (3,7), "invalid growth parameters")
    return when


def text(tool, scope, params, at):
    _require(tool == TOOL, "growth follow-up")
    validate(scope, params, at)
    k,w = params["k"],params["width_days"]
    return dict(
        zh=f"在 {at}，请复查{WIKI[scope][1]}昨天的访问增量前 {k} 名。按每天 UTC 零点已发布的最新完整数据，"
           f"比较相邻的两个 {w} 天，后期访问量减前期，要求逐日有记录。先列昨天的页号、两期访问量与增量。"
           "再把窗口滚动一天，在同一清单重新排名，增量相同按页号升序。按原顺序列出每页今天的增量、名次和留榜情况。"
           "给出移出窗口、由后期转入前期和新纳入这三天的访问量，算出增量变化。新一天缺记录时标记缺测。"
           f"附今天可排名页数和第 {k} 名的页号、增量，名额不足时门槛留空。",
        en=f"As of {at}, review yesterday's top {k} pages by visit gain among {WIKI[scope][2]}. "
           f"At each UTC midnight use the latest two consecutive {w}-day periods released in full. "
           "Subtract earlier from later visits, require observations every day and break ties by ascending page ID. "
           "Show yesterday's page IDs, totals and gains. Roll forward one day, re-rank the entire group, and "
           "give each original page's new gain, rank and retention in original order. Show visits on the dropped "
           "day, the day crossing into the earlier period and the added day, and the change in gain. Flag missing "
           f"new-day data separately. Give today's eligible count, plus ID and gain at rank {k} if available.")


def recompute(visits, args, previous):
    """Rebuild totals and ranks directly from page-days, independently of the boundary formula."""
    lo,mid,hi = [date.fromisoformat(args[k]) for k in ("start","split","stop")]
    days = [visits[lo+i*DAY] for i in range((hi-lo).days)]
    width = (mid-lo).days
    totals = {}
    for page in days[0]:
        if all(page in day for day in days):
            totals[page] = sum(d[page] for d in days[width:]) - sum(d[page] for d in days[:width])
    order = sorted(totals, key=lambda p: (-totals[p],p))
    ranks = {p:j for j,p in enumerate(order,1)}
    k = args["k"]
    cutoff = order[k-1] if len(order)>=k else None
    output = []
    for i,(page,earlier,later,old) in enumerate(previous,1):
        _require(later-earlier == old, "inconsistent original gain")
        new = totals.get(page)
        incoming = visits[hi-DAY].get(page)
        _require((new is None)==(incoming is None), "missing previously observed day")
        rank = ranks.get(page)
        outcome = "missing_new_day" if rank is None else ("retained" if rank<=k else "below_cut")
        output.append((i,page,old,visits[lo-DAY][page],visits[mid-DAY][page],incoming,
                       None if new is None else new-old,new,rank,len(order),cutoff,totals.get(cutoff),outcome))
    return output


class Backend(Source):
    def execute(self, tool, params, at, tenant, scope="all", prior=None):
        _require(tool in (PARENT,TOOL), "unsupported tool")
        now = validate(scope,params,at)
        previous = datetime.combine(now.date()-DAY,datetime.min.time())
        anchor = _wire(previous)
        for clock in (now,previous):
            if tenant not in ("alpha","beta") or not any(
                    owner==tenant and domain=="wiki" and datetime.fromisoformat(lo)<=clock<datetime.fromisoformat(hi)
                    for owner,domain,lo,hi in self.rules):
                return dict(tool=tool, status="denied", verified=True, verification="tenant_policy",
                            reason="no_active_wiki_scope", sql_calls=0, sql_ms=0.0, columns=[],rows=[],snapshot="")
        snap = f"daily/{scope}/{previous.date()}"
        if tool==PARENT:
            _require(prior is None, "unexpected parent input")
            result = super().execute(PARENT,params,anchor,tenant,scope)
            _require(result["verified"], "unverified earlier ranking")
            result.update(tool=PARENT,input_snapshot=result["snapshot"],snapshot=snap,origin_tenant=tenant)
            return result
        as_of,args = _bind(PARENT,params,now,tenant,self.rules)
        old_clock,bounds = _bind(PARENT,params,previous,tenant,self.rules)
        ids = _verify_leaders(prior,bounds,anchor,tenant,scope,self,snap,old_clock)
        _require(ids, "empty ranking must stop at the first step")
        args.update(page_ids=ids,old_deltas=[row[3] for row in prior["rows"]])
        self.db.execute("SET schema='live'")
        self.db.execute("SET VARIABLE cohort = ?",[scope])
        self.db.execute("SET VARIABLE as_of_time = ?",[as_of])
        _require(sha256(SQL[TOOL].encode()).hexdigest()==SQL_HASHES[TOOL], "SQL drift")
        start = perf_counter_ns()
        result = self.db.execute(SQL[TOOL],args)
        rows = result.fetchall()
        elapsed = (perf_counter_ns()-start)/1e6
        check_rows(SCHEMA,result.description,rows)
        ref = recompute(self.reference.scope(self.groups[scope]).visits,args,prior["rows"])
        _require(rows==ref and len(rows)==len(ids),"rolling gain decomposition or rank mismatch")
        return dict(tool=TOOL, scope=scope, scope_sha256=self.scope_hashes[scope], scope_size=len(self.groups[scope]),
                    as_of=_wire(as_of), snapshot=f"daily/{scope}/{now.date()}", source_snapshot=snap,
                    source_tool=PARENT, source_rows_sha256=prior["reference_sha256"], bindings=args,
                    origin_tenant=tenant, verified=True, verification="ordered_page_days", sql_ms=elapsed,
                    status="ok", sql_calls=1, sql_sha256=SQL_HASHES[TOOL], reference_sha256=_digest(ref),
                    columns=COLUMNS[TOOL].copy(), rows=[list(r) for r in rows],
                    null_cells=sum(v is None for row in rows for v in row))

    def follow(self,scope,params,at,tenant):
        first = self.execute(PARENT,params,at,tenant,scope)
        if first["status"] in ("denied","empty"):
            return [first]
        return [first,self.execute(TOOL,params,at,tenant,scope,prior=first)]


def run(scope,params,at,tenant):
    with closing(Backend()) as engine:
        return engine.follow(scope,params,at,tenant)
