"""Batch queries consuming an ordered growth_top result on the same daily snapshot."""
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from business.catalog.contract import check_rows
from expanded.wiki import ENTRIES, _bind, _digest, _instant, _require, _wire
from live.backend import Backend as LiveBackend, ADDED


UNIVERSE = "universe"
DAY = timedelta(days=1)
COLUMNS = {
    "wiki_calendar": "list_position page_id day_utc period visits".split(),
    "wiki_contribution": ("list_position page_id prior_day recent_day peak_gain "
                          "remaining_gain positive_days negative_days").split(),
    "wiki_edits": ("list_position page_id prior_edits recent_edits active_days "
                  "first_edit_utc last_edit_utc").split(),
}
TYPES = {
    "wiki_calendar": "BIGINT BIGINT DATE VARCHAR BIGINT".split(),
    "wiki_contribution": "BIGINT BIGINT DATE DATE BIGINT HUGEINT BIGINT BIGINT".split(),
    "wiki_edits": "BIGINT BIGINT BIGINT BIGINT BIGINT TIMESTAMP TIMESTAMP".split(),
}
TOOLS = tuple(COLUMNS)
SQL = {tool: (Path(__file__).parent / "sql" / (tool + ".sql")).read_text(encoding="utf8")
       for tool in sorted(TOOLS)}
SQL_HASHES = {tool: sha256(text.encode()).hexdigest() for tool,text in SQL.items()}
SCHEMA = {tool: {"outputs": [dict(name=n, sql_name=n, type=t)
                            for n,t in zip(COLUMNS[tool], TYPES[tool], strict=True)]} for tool in TOOLS}


def reference(data, tool, args):
    """Read only the independent decoder's page-days and distinct revision rows."""
    lo, mid, hi = (date.fromisoformat(args[key]) for key in ("start","split","stop"))
    width = (mid-lo).days
    _require(width == (hi-mid).days and width in (3,7), "Paired window required")
    ids = args["page_ids"]
    answers = []
    if tool == "wiki_edits":
        selected = {page: [] for page in ids}
        for page, _, ts, _ in data.edits:
            if page in selected and lo <= ts.date() < hi:
                selected[page].append(ts)
        for position, page in enumerate(ids, 1):
            times = selected[page]
            dates = [ts.date() for ts in times]
            before = sum(day < mid for day in dates)
            answers.append((position,page,before,len(times)-before,len(set(dates)),
                            min(times,default=None),max(times,default=None)))
        return answers
    _require(tool in ("wiki_calendar", "wiki_contribution"), "Unknown detail tool")
    for position, page in enumerate(ids, 1):
        # An eligible growth_top page must have every day. A missing key is
        # a contract error, never a zero measurement or a reason to drop it.
        counts = [data.visits[lo + d*DAY][page] for d in range(2*width)]
        if tool == "wiki_calendar":
            answers.extend((position,page,lo+d*DAY,"prior" if d<width else "recent",n)
                           for d,n in enumerate(counts))
        else:
            gains = [counts[d+width]-counts[d] for d in range(width)]
            peak = gains.index(max(gains))
            answers.append((position,page,lo+peak*DAY,mid+peak*DAY,gains[peak],
                            sum(gains)-gains[peak],sum(v>0 for v in gains),sum(v<0 for v in gains)))
    return answers


def _verify_leaders(prior, args, at, tenant, scope, engine, snap, as_of):
    _require(isinstance(prior,dict) and prior.get("verified") is True, "Verified growth_top result required")
    _require(prior.get("tool","growth_top") == "growth_top" and prior.get("origin_tenant") == tenant
             and prior.get("sql_sha256") == engine.sql_hashes["growth_top"]
             and prior.get("columns") == [c["name"] for c in ENTRIES["growth_top"]["outputs"]]
             and prior.get("scope") == scope and prior.get("scope_sha256") == engine.scope_hashes[scope]
             and prior.get("scope_size") == len(engine.groups[scope]) and prior.get("bindings") == args
             and prior.get("as_of") == _wire(as_of) and prior.get("snapshot") == snap,
             "Invalid prior tool, tenant, scope, parameters or time")
    rows = prior["rows"]
    _require(prior["status"] == ("ok" if rows else "empty"), "Invalid growth_top status")
    expected = engine.reference.answers("growth_top",args,at,engine.groups[scope])
    _require(rows == [list(r) for r in expected] and _digest(rows) == prior["reference_sha256"],
             "Wrong growth_top membership or ordering")
    return [row[0] for row in rows]


class Backend(LiveBackend):
    def __init__(self, root=None):
        from chain.roster import Backend as Universe
        super().__init__(root)
        try:
            self.universe = Universe()
            self.closers.append(self.universe)
            _require(self.universe.rules == self.base.rules, "Roster authorization mismatch")
            self.groups[UNIVERSE] = self.universe.groups[UNIVERSE]
            self.scope_hashes[UNIVERSE] = self.universe.scope_hashes[UNIVERSE]
            _require(all(self.groups[UNIVERSE].isdisjoint(self.groups[g]) for g in ("all", ADDED)),
                     "Unexpected page overlap")
            for key,digest in self.universe.source_hashes.items():
                _require(self.source_hashes.get(key,digest) == digest, "Conflicting input digest")
                self.source_hashes[key] = digest
            self.sql_hashes = {**self.sql_hashes, **SQL_HASHES}
        except BaseException:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, scope="all", prior=None):
        when = _instant(at)
        allowed = any(owner == tenant and domain == "wiki"
                      and datetime.fromisoformat(lo) <= when < datetime.fromisoformat(hi)
                      for owner,domain,lo,hi in self.base.rules)
        if not allowed:
            return self.base.execute(tool,params,at,tenant,scope)
        _require(scope in self.groups, "Unknown page cohort")
        snap = f"daily/{scope}/{when.date()}"
        if tool in TOOLS:
            engine = {ADDED: self.extra, UNIVERSE: self.universe}.get(scope, self.base)
            return self._follow(engine, tool, params, at, tenant, scope, prior, when, snap)
        _require(prior is None, "Standalone query does not take a prior result")
        if scope == UNIVERSE:
            result = self.universe.execute(tool,params,at,tenant,scope)
            _require(result["verified"] and result["scope_sha256"] == self.scope_hashes[scope],
                     "Universe verification failed")
            result["input_snapshot"], result["snapshot"] = result["snapshot"], snap
        else:
            result = super().execute(tool,params,at,tenant,scope)
        if tool == "growth_top":
            result["origin_tenant"] = tenant
        return result

    def _follow(self, engine, tool, params, at, tenant, scope, prior, when, snap):
        as_of, bounds = _bind("growth_top", params, when, tenant, self.base.rules)
        ids = _verify_leaders(prior,bounds,at,tenant,scope,engine,snap,as_of)
        args = {k: bounds[k] for k in ("start","split","stop")}
        args["page_ids"] = ids
        result = dict(scope=scope,scope_size=len(engine.groups[scope]),scope_sha256=engine.scope_hashes[scope],
                      snapshot=snap,input_snapshot=prior["input_snapshot"],as_of=_wire(as_of),
                      bindings=args,sql_sha256=SQL_HASHES[tool],source_tool="growth_top",
                      source_rows_sha256=prior["reference_sha256"])
        if not ids:
            return dict(result,status="skipped",reason="empty_growth_top",sql_calls=0,sql_ms=0.0,
                        columns=[],rows=[],verified=True,verification="empty_input")
        # A different request may have run on this connection since the
        # ranking was produced. Rebind time and scope on every call.
        db = engine.db
        if engine is self.base:
            db.execute("SET schema='live'")
            db.execute("SET VARIABLE cohort = ?", [scope])
        db.execute("SET VARIABLE as_of_time = ?", [as_of])
        start = perf_counter_ns()
        query = db.execute(SQL[tool],args)
        rows = query.fetchall()
        elapsed = (perf_counter_ns()-start)/1e6
        check_rows(SCHEMA[tool],query.description,rows)
        expected = reference(engine.reference.scope(engine.groups[scope]),tool,args)
        _require(rows == expected, "Ordered batch disagrees with independent source observations")
        return dict(result,status="ok",sql_calls=1,sql_ms=elapsed,columns=COLUMNS[tool].copy(),
                    rows=[list(map(_wire,row)) for row in rows],verified=True,verification="python_input_rows",
                    reference_sha256=_digest(expected),null_cells=sum(v is None for row in rows for v in row))
