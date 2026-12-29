"""Two new follow-ups to growth_top on every daily observation cohort."""
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from business.catalog.contract import check_rows
from chain import wiki as chain
from expanded.wiki import DAY, _bind, _digest, _instant, _require, _wire


COHORT = "cohort"
COLUMNS = {
    "wiki_streak": "list_position page_id first_recent_day last_recent_day positive_span_days streak_gain".split(),
    "wiki_edit_overlap": ("list_position page_id edited_days edited_positive_days unedited_days "
                          "edited_gain unedited_gain").split(),
}
TYPES = {
    "wiki_streak": "BIGINT BIGINT DATE DATE BIGINT HUGEINT".split(),
    "wiki_edit_overlap": "BIGINT BIGINT BIGINT BIGINT BIGINT HUGEINT HUGEINT".split(),
}
TOOLS = tuple(COLUMNS)
SQL = {tool: (Path(__file__).parent / "sql" / (tool + ".sql")).read_text(encoding="utf8")
       for tool in TOOLS}
SQL_HASHES = {tool: sha256(text.encode()).hexdigest() for tool,text in SQL.items()}
SCHEMA = {tool: {"outputs": [dict(name=n, sql_name=n, type=t)
                            for n,t in zip(COLUMNS[tool],TYPES[tool],strict=True)]} for tool in TOOLS}


def longest(gains, first_day):
    """Keep the first strictly longest positive run. Ties ignore the total gain."""
    start = end = None
    best_days = total = run = subtotal = 0
    for j,gain in enumerate(gains):
        if gain <= 0:
            run = subtotal = 0
            continue
        run += 1
        subtotal += gain
        if run > best_days:
            best_days,total = run,subtotal
            end = first_day+j*DAY
            start = end-(run-1)*DAY
    return start,end,best_days,total


def reference(data, tool, args):
    """Use the independent decoder. A missing day on a ranked page is an error."""
    lo,mid,hi = (date.fromisoformat(args[key]) for key in ("start","split","stop"))
    width = (mid-lo).days
    _require(tool in TOOLS and width in (3,7) and width == (hi-mid).days, "Invalid paired window")
    if tool == "wiki_edit_overlap":
        edited = {i:set() for i in args["page_ids"]}
        for i,_,ts,_ in data.edits:
            if i in edited and mid <= ts.date() < hi:
                edited[i].add(ts.date())
    result = []
    for position,page in enumerate(args["page_ids"],1):
        gains = [data.visits[mid+d*DAY][page]-data.visits[lo+d*DAY][page] for d in range(width)]
        if tool == "wiki_streak":
            result.append((position,page,*longest(gains,mid)))
        else:
            with_edit = [n for d,n in enumerate(gains) if mid+d*DAY in edited[page]]
            without_edit = [n for d,n in enumerate(gains) if mid+d*DAY not in edited[page]]
            result.append((position,page,len(with_edit),sum(n>0 for n in with_edit),len(without_edit),
                           sum(with_edit) if with_edit else None,sum(without_edit) if without_edit else None))
    return result


class Backend(chain.Backend):
    def __init__(self, root=None):
        from scale.roster import Backend as Cohort
        super().__init__(root)
        try:
            self.cohort = Cohort()
            self.closers.append(self.cohort)
            _require(self.cohort.rules == self.base.rules, "Cohort authorization mismatch")
            ids = self.cohort.groups[COHORT]
            _require(len(ids) == 50000 and all(ids.isdisjoint(self.groups[key])
                     for key in ("all", chain.ADDED, chain.UNIVERSE)), "Overlapping page cohorts")
            self.groups[COHORT] = ids
            self.scope_hashes[COHORT] = self.cohort.scope_hashes[COHORT]
            for name,value in self.cohort.source_hashes.items():
                _require(self.source_hashes.get(name,value) == value, "Conflicting input digest")
                self.source_hashes[name] = value
            self.sql_hashes.update(SQL_HASHES)
        except BaseException:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, scope="all", prior=None):
        if scope != COHORT and tool not in TOOLS:
            return super().execute(tool,params,at,tenant,scope,prior)
        when = _instant(at)
        if not any(owner == tenant and domain == "wiki"
                   and datetime.fromisoformat(lo) <= when < datetime.fromisoformat(hi)
                   for owner,domain,lo,hi in self.base.rules):
            return self.base.execute(tool,params,at,tenant,scope)
        _require(scope in self.groups, "Unknown observation cohort")
        snapshot = f"daily/{scope}/{when.date()}"
        if tool in TOOLS:
            engine = {COHORT:self.cohort, chain.ADDED:self.extra, chain.UNIVERSE:self.universe}.get(scope,self.base)
            return self._detail(engine,tool,params,at,tenant,scope,prior,when,snapshot)
        if tool in chain.TOOLS:
            return self._follow(self.cohort,tool,params,at,tenant,scope,prior,when,snapshot)
        _require(prior is None, "Unexpected prior result")
        r = self.cohort.execute(tool,params,at,tenant,scope)
        _require(r["verified"] and r["scope_sha256"] == self.scope_hashes[scope], "Cohort mismatch")
        r["input_snapshot"],r["snapshot"] = r["snapshot"],snapshot
        if tool == "growth_top":
            r["origin_tenant"] = tenant
        return r

    def _detail(self,engine,tool,params,at,tenant,scope,prior,when,snapshot):
        as_of,bounds = _bind("growth_top",params,when,tenant,self.base.rules)
        ids = chain._verify_leaders(prior,bounds,at,tenant,scope,engine,snapshot,as_of)
        args = {key:bounds[key] for key in ("start","split","stop")}
        args["page_ids"] = ids
        result = dict(scope=scope,scope_size=len(engine.groups[scope]),scope_sha256=engine.scope_hashes[scope],
                      snapshot=snapshot,input_snapshot=prior["input_snapshot"],as_of=_wire(as_of),
                      bindings=args,sql_sha256=SQL_HASHES[tool],source_tool="growth_top",
                      source_rows_sha256=prior["reference_sha256"])
        if not ids:
            return dict(result,status="skipped",reason="empty_growth_top",sql_calls=0,sql_ms=0.0,
                        columns=[],rows=[],verified=True,verification="empty_input")
        db = engine.db
        if engine is self.base:
            db.execute("SET schema='live'")
            db.execute("SET VARIABLE cohort = ?",[scope])
        db.execute("SET VARIABLE as_of_time = ?",[as_of])
        start = perf_counter_ns()
        query = db.execute(SQL[tool],args)
        rows = query.fetchall()
        elapsed = (perf_counter_ns()-start)/1e6
        check_rows(SCHEMA[tool],query.description,rows)
        expected = reference(engine.reference.scope(engine.groups[scope]),tool,args)
        _require(rows == expected and len(rows) == len(ids), "Incorrect follow-up result")
        return dict(result,status="ok",sql_calls=1,sql_ms=elapsed,columns=COLUMNS[tool].copy(),
                    rows=[list(map(_wire,row)) for row in rows],verified=True,verification="python_input_rows",
                    reference_sha256=_digest(expected),null_cells=sum(v is None for row in rows for v in row))
