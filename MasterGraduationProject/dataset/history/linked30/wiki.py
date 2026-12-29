"""Run four deterministic page analyses against the signed February inputs.

Keep only the input tables and independent evidence decoders between calls.
Both SQL steps use the current arrival's authorized cohort and daily clock.
A separate verifier reconstructs each ordered result from the raw observations.
"""
from bisect import bisect_right
from datetime import datetime
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
from time import perf_counter_ns

from affinity import pages as affinity
from business.catalog.contract import check_rows
from continuity import pages as continuity
from expanded.wiki import (CATALOG, DEFAULT_ROOT, ENTRIES, HISTORY, _bind, _digest,
                           _instant, _require, _verified, _wire, duckdb)
from live.daily import _bindings as daily_bind

FOLLOW = continuity.FOLLOW | affinity.FOLLOW
FAMILIES = (continuity, affinity)
CONTRACTS = {
    continuity: "164ea592e61cf6b3add2497416f7c3434f625aa753e4d13faee720f7e8004b92",
    affinity: "f1aa4201926a3064b76aef049c2a4c14f6bbc39f26c3097380e178c1eea3f98a",
}


@lru_cache(maxsize=1)
def _inputs():
    data = affinity.Inputs()
    for family in FAMILIES:
        contracts = json.loads(_verified(family.OUT / "report.json", CONTRACTS[family]))["contracts"]
        for parent, child in family.FOLLOW.items():
            sql = data.signed(HISTORY / "business" / (parent + ".sql")).read_text(encoding="utf8")
            contract = contracts[parent]
            _require(sha256(sql.encode()).hexdigest() == contract["parent_sha256"] == ENTRIES[parent]["sql_sha256"]
                     and contract["detail"] == child and family.SQL_HASHES[child] == contract["detail_sha256"]
                     and contract["columns"] == family.SCHEMA[child]["outputs"], "Changed page analysis contract")
            data.queries[parent] = sql
    data.scope_hashes = {key: _digest(ids) for key, ids in data.groups.items()}
    return data


@lru_cache(maxsize=1)
def _changes():
    rel = "febversions540/versions.parquet"
    path = DEFAULT_ROOT / rel
    _verified(path, CATALOG["source_sha256"][rel])
    with duckdb.connect(":memory:", config={"threads": 1}) as db:
        times = sorted(t for t, in db.execute("SELECT ts FROM read_parquet(?)", [str(path)]).fetchall())
    _require(len(times) == 1233, "Incorrect revision timeline")
    return times


def _context(r):
    data = _inputs()
    parent, child = r["steps"]
    scope, tenant, params = r["object"], r["tenant"], r["params"]
    _require(r["scope"] == "wiki" and scope in data.groups and parent in FOLLOW
             and FOLLOW[parent] == child == r["intent"] and r["source_request"]
             and r["source_request"] != r["id"], "Invalid linked Wikimedia request")
    when = _instant(r["at"])
    allowed = any(owner == tenant and domain == "wiki" and datetime.fromisoformat(a) <= when < datetime.fromisoformat(b)
                  for owner, domain, a, b in data.rules)
    if not allowed:
        return None
    family = continuity if parent in continuity.FOLLOW else affinity
    _require(parent != affinity.GAP or scope not in continuity.EXTRA, "Missing daily identity evidence")
    if parent != affinity.EDIT:
        _require(params.get("k") in (10, 20), "Unsupported list size")
    if parent in ("repeat_leaders", affinity.GAP):
        _require(params.get("min_days") == 2, "Unsupported minimum duration")
    bind = daily_bind if parent == affinity.GAP else _bind
    clock, bounds = bind(parent, params, when, tenant, data.rules)
    day = clock.date()
    source = (f"wiki-{scope}-v1/{day}" if scope in continuity.EXTRA
              else f"wiki-p325-v2/{day}/revision-events-{bisect_right(_changes(), when)}")
    common = dict(scope=scope, scope_size=len(data.groups[scope]), scope_sha256=data.scope_hashes[scope],
                  snapshot=f"daily/{scope}/{day}", input_snapshot=source, as_of=_wire(clock),
                  host="local", verified=True, verification="python_input_rows", sql_calls=1)
    return family, clock, bounds, common


def _trace(r, steps):
    status = steps[0]["status"]
    follow = {"ok": "executed", "empty": "empty_parent", "denied": "denied"}[status]
    return dict(id=r["id"], at=r["at"], status=status, steps=steps,
                derived=dict(source_request=r["source_request"], follow_up=follow))


def _denied(r):
    return _trace(r, [dict(tool=r["steps"][0], host="local", status="denied", verified=True,
                           verification="tenant_policy", reason="no_active_wiki_scope",
                           scope=r["object"], scope_size=0, scope_sha256="", snapshot="",
                           sql_calls=0, sql_ms=0.0, columns=[], rows=[])])


def _step(common, tool, args, schema, rows, prior=None):
    wire = [list(map(_wire, row)) for row in rows]
    digest = ENTRIES[tool]["sql_sha256"] if prior is None else (continuity.SQL_HASHES | affinity.SQL_HASHES)[tool]
    step = dict(common, tool=tool, bindings=args, status="ok" if rows else "empty",
                columns=[c["sql_name"] for c in schema["outputs"]], rows=wire,
                sql_sha256=digest, null_cells=sum(v is None for row in rows for v in row),
                reference_sha256=_digest(wire))
    if tool == affinity.GAP:
        step.update(executed_sql_sha256=digest, sql_variant="original")
    if prior is not None:
        _require(len(wire) == len(prior["rows"]) and wire, "Missing page or interval")
        step.update(source_tool=prior["tool"], source_rows_sha256=prior["reference_sha256"],
                    source_snapshot=prior["snapshot"])
    return step


# Only the independent decoders survive connection closure. No request, SQL
# output, ordered binding or receipt is stored in this table.
_evidence = {}


def _reference(family, scope):
    key = family, scope
    if key not in _evidence:
        data = _inputs()
        paths = data.sections(scope)
        with duckdb.connect(":memory:", config={"threads": 1}) as db:
            _evidence[key] = family.Evidence(db, paths, data.groups[scope])
    return _evidence[key]


def _expected(ref, family, parent, args, prior):
    if prior is None:
        return ref.parent(parent, args)
    # The two independently written reference APIs index their detail step
    # by the child and by the parent respectively.
    return ref.detail(FOLLOW[parent] if family is continuity else parent, args)


def verify(r, t):
    """Validate the serialized trace by reduction of signed raw facts, without business SQL."""
    context = _context(r)
    if context is None:
        _require(t == _denied(r), "Invalid refusal")
        return True
    family, _, bounds, common = context
    parent, child = r["steps"]
    ref = _reference(family, r["object"])
    rows = ref.parent(parent, bounds)
    first = _step(common, parent, bounds, ENTRIES[parent], rows)
    steps = [first]
    if rows:
        args = family.detail_args(parent, bounds, first["rows"])
        values = _expected(ref, family, parent, args, first)
        steps.append(_step(common, child, args, family.SCHEMA[child], values, first))
    _require(len(t["steps"]) == len(steps), "Invalid number of SQL steps")
    for expected, actual in zip(steps, t["steps"], strict=True):
        sql_ms, total_ms = actual["sql_ms"], actual["elapsed_with_reference_ms"]
        _require(all(type(v) in (float, int) and isfinite(v) for v in (sql_ms, total_ms))
                 and 0 < sql_ms <= total_ms, "Invalid execution time")
        expected.update(sql_ms=sql_ms, elapsed_with_reference_ms=total_ms)
    # JSON comparison distinguishes booleans from integers and decimal from integral values.
    _require(json.dumps(_trace(r, steps), sort_keys=True) == json.dumps(t, sort_keys=True),
             "Independent Wikimedia receipt mismatch")
    return True


class Engine:
    """One thread, one read-only input view per active cohort."""
    verify = staticmethod(verify)

    def __init__(self):
        self.inputs = _inputs()
        self.backends = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        for backend in self.backends.values():
            backend.close()
        self.backends.clear()

    def run(self, r):
        context = _context(r)
        if context is None:
            return _denied(r)
        family, clock, bounds, common = context
        scope = r["object"]
        if scope not in self.backends:
            # Affinity includes the cells view required by unmatched_runs.
            backend = self.backends[scope] = affinity.Backend(self.inputs, scope)
            _evidence[affinity, scope] = backend.reference
        db = self.backends[scope].db
        ref = _reference(family, scope)
        db.execute("SET VARIABLE clock = ?", [clock])
        parent, child = r["steps"]
        steps = []
        for tool in (parent, child):
            prior = steps[0] if steps else None
            if prior is None:
                args, schema, sql = bounds, ENTRIES[parent], self.inputs.queries[parent]
            else:
                args = family.detail_args(parent, bounds, prior["rows"])
                schema, sql = family.SCHEMA[child], family.SQL[child]
            start = perf_counter_ns()
            query = db.execute(sql, args)
            rows = query.fetchall()
            sql_ms = (perf_counter_ns() - start) / 1e6
            check_rows(schema, query.description, rows)
            expected = _expected(ref, family, parent, args, prior)
            _require(rows == expected, "Independent ordered SQL result mismatch")
            step = _step(common, tool, args, schema, rows, prior)
            step.update(sql_ms=sql_ms, elapsed_with_reference_ms=(perf_counter_ns() - start) / 1e6)
            steps.append(step)
            if not rows:
                break
        return _trace(r, steps)
