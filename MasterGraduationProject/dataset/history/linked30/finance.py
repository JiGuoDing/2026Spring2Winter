"""Execute one paired filing analysis and check it from the signed input facts.

Run from dataset/history. Keep an Engine open over the stream. Only source
projections are retained between requests. No previous execution trace is read.
"""
from datetime import datetime
from functools import cache
import json
from math import isfinite

from affinity import reports as affinity
from continuity import reports as continuity
from expanded.sec import OPENING
from live.finance import FIN
from unified.sec import RECEIPT, RESULTS, _bind, _check, _checked, _json_cell, reference

PARENTS = {**continuity.PARENTS, **affinity.PARENTS}
TOOLS = tuple(PARENTS)
PARAMS = {affinity.RANK: {"report_day", "k"}, continuity.NOTICES: {"days"}}
RULES = json.loads(_checked(RESULTS / "filing_business_v1.json", RECEIPT))["report"]["rules"]


def _request(r):
    tool = r["intent"]
    _check(r["scope"] == "filings" and tool in PARENTS
           and r["steps"] == [PARENTS[tool], tool], "filing plan")
    _check(type(r["source_request"]) is str and r["source_request"]
           and r["source_request"] != r["id"], "source request")
    _check(r["object"] in FIN["groups"] and type(r["params"]) is dict
           and r["params"].keys() == PARAMS.get(tool, set()), "filing scope or parameters")
    args = _bind(PARENTS[tool].split("/")[-1], r["params"], r["at"], r["tenant"])
    clock = args["clock"]
    _check(OPENING <= clock < datetime(2025, 3, 1), "outside February 2025")
    allowed = any(tenant == r["tenant"] and scope == "filings"
                  and datetime.fromisoformat(lo) <= clock < datetime.fromisoformat(hi)
                  for tenant, scope, lo, hi in RULES)
    return (affinity if tool in affinity.TOOLS else continuity), args, allowed


def _denial(parent):
    return dict(tool=parent, host="local", status="denied", verified=True, sql_calls=0,
                sql_ms=0.0, columns=[], rows=[], snapshot="", verification="tenant_policy",
                reason="no_active_filing_scope")


def _trace(r, steps, follow):
    return dict(id=r["id"], at=r["at"], steps=steps, status=steps[0]["status"],
                derived=dict(source_request=r["source_request"], follow_up=follow))


class Engine:
    """The existing backend checks each executed statement against Python facts."""

    def __enter__(self):
        self.backend = affinity.Backend()
        return self

    def __exit__(self, *exc):
        self.backend.close()

    def run(self, r):
        family, _, allowed = _request(r)
        parent, tool = r["steps"]
        if not allowed:
            return _trace(r, [_denial(parent)], "denied")
        args = (dict(r["params"], portfolio=r["object"]), r["at"], r["tenant"])
        first = dict(self.backend.execute(parent, *args), tool=parent, host="local")
        _check(first["verified"] and first["sql_calls"] == 1 and
               first["status"] == ("ok" if first["rows"] else "empty"), "unverified first step")
        if not first["rows"]:
            return _trace(r, [first], "empty_parent")
        if not family._keys(tool, first["rows"]):
            return _trace(r, [first], "no_detail")
        second = dict(self.backend.execute(tool, *args, prior=first), tool=tool, host="local")
        _check(second["verified"] and second["sql_calls"] == 1 and second["status"] == "ok"
               and second["rows"] and first["snapshot"] == second["snapshot"], "unverified detail")
        return _trace(r, [first, second], "executed")


@cache
def _facts():
    """Load projections once for independent verification, even in a fresh process."""
    source = affinity.Backend()
    try:
        return source.data, source.corrections, source.question_rows, source.cash
    finally:
        source.close()


def _selected(tool, rows):
    # Derive the child input again from independently computed rows.
    if tool in (affinity.RANK, continuity.NOTICES):
        return [[r[0], r[1]] for r in rows]
    if tool == affinity.SHARE:
        return [[cik, latest, prior, str((num > 0) - (num < 0))]
                for cik, latest, prior, num, _ in rows]
    if tool == continuity.QUESTIONS:
        return [[r[0], r[1]] for r in rows if r[2] or not r[3]]
    return [r[0] for r in rows if r[2] or any(n < r[1] for n in r[3:])]


def _expected(r, family, args):
    parent, tool = r["steps"]
    (docs, amendments, questions, known), corrections, question_rows, cash = _facts()
    group, clock = r["object"], args["clock"]
    members = FIN["groups"][group]
    selected = [d for d in docs if (group == "all" or d[1] in members) and d[4] <= clock]
    visible = sorted((a, ready, sorted(v for v in amendments[a] if v <= clock))
                     for a, _, _, _, ready in selected)
    digest = reference.signature([OPENING, group, members])
    stamp = reference.signature([FIN["source"], digest, visible])
    common = dict(host="local", verified=True, sql_calls=1, portfolio=group,
                  portfolio_sha256=digest, portfolio_size=len({d[1] for d in selected}),
                  scope_bindings={} if group == "all" else {"members": members},
                  snapshot=f"filings-v2/{clock.date()}/{stamp}", visible_reports=len(visible),
                  pending_corrections=sum(bool(v[2]) for v in visible))

    def step(name, columns, raw, params, sql, scoped, verification):
        return dict(**common, tool=name, columns=columns,
                    rows=[[_json_cell(v) for v in row] for row in raw],
                    null_cells=sum(v is None for row in raw for v in row),
                    status="ok" if raw else "empty", verification=verification,
                    bindings=dict(tenant=r["tenant"], clock=r["at"], **params),
                    sql_sha256=sql[name], scoped_sql_sha256=(sql if group == "all" else scoped)[name],
                    reference_sha256=reference.signature(raw))

    raw = reference.answers((selected, amendments, questions, known), args)[parent.split("/")[-1]]
    first = step(parent, family.PARENT_COLUMNS[tool], raw, r["params"],
                 FIN["sql"], FIN["scoped_sql"], "python_filing_facts")
    if not raw:
        return _trace(r, [first], "empty_parent")
    keys = _selected(tool, first["rows"])
    if not keys:
        return _trace(r, [first], "no_detail")
    if family is affinity:
        raw = affinity.recompute(tool, keys, selected, amendments, known, cash, clock)
    else:
        raw = continuity.recompute(tool, keys, clock, selected, corrections, question_rows, known)
    _check(raw, "selected filing keys without details")
    second = step(tool, family.COLUMNS[tool], raw, {family.KEYS[tool]: keys},
                  family.SQL_HASHES, family.SCOPED_HASHES, "ordered_filing_facts")
    second.update(source_tool=parent, source_rows_sha256=first["reference_sha256"])
    return _trace(r, [first, second], "executed")


def verify(r, t):
    """Raise on a scope, clock, lineage, binding, status or ordered result mismatch."""
    family, args, allowed = _request(r)
    expected = (_expected(r, family, args) if allowed
                else _trace(r, [_denial(r["steps"][0])], "denied"))
    _check(type(t["steps"]) is list and len(t["steps"]) == len(expected["steps"]), "step count")
    if allowed:
        for actual, required in zip(t["steps"], expected["steps"], strict=True):
            elapsed = actual.get("sql_ms")
            _check(type(elapsed) in (int, float) and isfinite(elapsed) and elapsed > 0, "SQL time")
            required["sql_ms"] = elapsed
    # Ordinary Python equality would accept a number in place of a boolean.
    _check(json.dumps(expected, sort_keys=True, allow_nan=False)
           == json.dumps(t, sort_keys=True, allow_nan=False), "filing trace " + r["id"])
    return True
