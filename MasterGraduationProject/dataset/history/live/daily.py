"""Daily observation gaps and within-window edits; arrival-time size bands.

The page roster, visit release lag and revision history are shared with the
expanded executor. No old result is reused. The 41-day source is independent of
the opening-only cells. A missing length gets its own band in live queries.
"""
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter_ns

from business.catalog.contract import bind, check_rows
from expanded.scopes import wiki_groups
from expanded.wiki import (
    Backend as Base, CATALOG, DEFAULT_ROOT, ENTRIES, HISTORY, DAY,
    _digest, _instant, _require, _verified, _wire, duckdb, source_hashes as base_hashes,
)

DEFAULT_SOURCES = HISTORY / "results/live_sources"
MANIFEST_SHA = "8637d778abf4d60bb4ab8609fca86efa77698a47a405b439e026249bebe0270e"
SIZE = "extended/ref_per_size"
TOOLS = {SIZE, "extended/daily_coverage", "extended/edited_missing",
         "extended/unmatched_runs", "extended/byte_changes"}


def profile(tool):
    _require(tool in TOOLS, "unexpected daily extension")
    return "arrival" if tool == SIZE else "daily"


def runtime_query(tool, sql=None):
    """Do not edit the old script. Its ELSE branch classified NULL as long."""
    _require(tool in TOOLS, "unexpected daily SQL")
    if sql is None:
        sql = (HISTORY / "business" / ENTRIES[tool]["sql_file"]).read_text(encoding="utf8")
    _require(sha256(sql.encode()).hexdigest() == ENTRIES[tool]["sql_sha256"], f"SQL drift: {tool}")
    if tool == SIZE:
        marker = "CASE WHEN p.nbytes<$min_bytes"
        _require(sql.count(marker) == 1, "size expression changed")
        return sql.replace(marker, "CASE WHEN p.nbytes IS NULL THEN 'unknown' WHEN p.nbytes<$min_bytes")
    return sql


def _bindings(tool, params, when, tenant, rules):
    mode = profile(tool)
    entry = dict(ENTRIES[tool], time_profile="revision" if mode == "arrival" else mode)
    point = when if mode == "arrival" else datetime.combine(when.date(), datetime.min.time())
    values = dict(params)
    if mode == "daily":
        width = values.pop("width_days", None)
        _require(type(width) is int and width in (3, 7) and not {"start", "stop"} & values.keys(),
                 "expected an audited half-window without supplied dates")
        values.update(start=point.date() - (2*width+1)*DAY, stop=point.date() - DAY)
    resolved = bind(entry, values, tenant=tenant, arrival=when, as_of=point, rules=rules)
    return point, {k: _wire(v) for k, v in resolved.items()}


def _state(exact, missing, other, alias):
    if exact is not None:
        return "direct_positive" if exact > 0 else "direct_zero"
    if other is not None:
        return "other_id"
    if alias is not None:
        return "other_title"
    return "missing_id_only" if missing is not None else "no_row"


def _sum(items):
    known = [v for v in items if v is not None]
    return sum(known) if known else None


class Reference:
    """Decode raw facts with a separate connection, no SQL reductions."""

    def __init__(self, root, folder):
        with duckdb.connect(":memory:", config={"threads": 1}) as c:
            def read(path):
                return c.execute("FROM read_parquet(?)", [str(path)]).fetchall()

            refs = {(i, r): n for i, r, _, _, n, _ in read(root / "bizsource420/sources.parquet")}
            self.opening = {i: (n, refs.get((i, r))) for i, _, r, n, *_ in read(root / "bizsource420/pages.parquet")}
            self.versions = sorted((t, rev, page, size, n) for page, t, rev, _, _, _, _, size, n, *_
                                   in read(root / "febversions540/versions.parquet"))
            self.edits = read(folder / "daily_edit_size.parquet")
            self.observations = defaultdict(dict)
            cursor = c.execute("FROM read_parquet(?)", [str(folder / "daily_cells.parquet")])
            while chunk := cursor.fetchmany(16384):
                for i, day, ready, exact, missing, other, alias, state in chunk:
                    _require(ready == datetime.combine(day + 2*DAY, datetime.min.time()),
                             "unexpected statistical publication")
                    derived = _state(exact, missing, other, alias)
                    _require(state == derived, "observation classification disagrees")
                    if derived != "no_row":
                        self.observations[day][i] = (derived, exact, missing)

    def answers(self, tool, params, when, ids):
        if tool == SIZE:
            latest = {i: self.opening[i] for i in ids}
            for ts, _, i, size, n in self.versions:
                if ts > when:
                    break
                if i in ids:
                    latest[i] = size, n
            grouped = defaultdict(list)
            for size, n in latest.values():
                band = "unknown" if size is None else "short" if size < params["min_bytes"] else "long"
                grouped[band].append((size, n))
            return [(band, len(items), sum(n is not None for _, n in items),
                     _sum(n for _, n in items), _sum(b for b, n in items if n is not None))
                    for band, items in sorted(grouped.items())]

        # Derive the last available statistical day independently of SQL bindings.
        days = [when.date() - n*DAY for n in range(2*params["width_days"]+1, 1, -1)]
        if tool == "extended/byte_changes":
            events = {r: (i, t, par, b) for i, r, t, par, b in self.edits if i in ids and t.date() in days}
            diff = defaultdict(list)
            for i, t, par, b in events.values():
                prior = events.get(par)
                ok = prior and prior[0] == i and prior[1] <= t and b is not None and prior[3] is not None
                diff[i].append(b-prior[3] if ok else None)
            return [(i, len(v) - v.count(None), v.count(None), _sum(max(n, 0) for n in v if n is not None),
                     _sum(v)) for i, v in sorted(diff.items())]
        if tool == "extended/edited_missing":
            active = {(i, t.date()) for i, _, t, _, _ in self.edits if i in ids and t.date() in days}
            grouped = defaultdict(list)
            for i, d in active:
                grouped[self.observations[d].get(i, ("no_row",))[0]].append(i)
            return [(label, len(pages), len(set(pages))) for label, pages in sorted(grouped.items())]
        if tool == "extended/daily_coverage":
            answer = []
            for d in days:
                grouped = defaultdict(list)
                for i, (label, exact, missing) in self.observations[d].items():
                    if i in ids:
                        grouped[label].append((exact, missing))
                no_row = len(ids) - sum(map(len, grouped.values()))
                if no_row:
                    answer.append((str(d), "no_row", no_row, None, None))
                for label, items in grouped.items():
                    answer.append((str(d), label, len(items), _sum(x for x, _ in items), _sum(u for _, u in items)))
            return sorted(answer)
        _require(tool == "extended/unmatched_runs", "unknown reference")
        evidence = [self.observations[d] for d in days]
        out = []
        for i in ids:
            first = 0
            for offset in range(len(days)+1):
                if offset == len(days) or evidence[offset].get(i, (None, None))[1] is not None:
                    if offset-first >= params["min_days"]:
                        out.append((i, str(days[first]), offset-first))
                    first = offset+1
        return sorted(out, key=lambda v: (-v[2], v[0], v[1]))[:params["k"]]


class Backend(Base):
    def __init__(self, root=None, sources_dir=None, groups=None):
        self.root = DEFAULT_ROOT if root is None else Path(root)
        folder = DEFAULT_SOURCES if sources_dir is None else Path(sources_dir)
        manifest = json.loads(_verified(folder / "daily_manifest.json", MANIFEST_SHA))
        self.sql_hashes = {t: ENTRIES[t]["sql_sha256"] for t in sorted(TOOLS)}
        self.queries = {t: runtime_query(t) for t in self.sql_hashes}
        self.executed_sql_hashes = {t: sha256(sql.encode()).hexdigest() for t, sql in self.queries.items()}
        self.source_hashes = base_hashes()
        policy = "results/filing_business_v1.json"
        self.rules = json.loads(_verified(HISTORY / policy, CATALOG["receipt_sha256"][policy]))["report"]["rules"]
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                                     "max_temp_directory_size": "0B"})
        try:
            self._load()
            self._register(wiki_groups(self.root) if groups is None else groups)
            self.source_hashes["results/live_sources/daily_manifest.json"] = MANIFEST_SHA
            for table, predicate in (("cells", "ready <= getvariable('as_of_time')"),
                                     ("edit_size", "ts < getvariable('as_of_time')")):
                name = f"daily_{table}.parquet"
                digest = manifest["files"][name]
                _verified(folder / name, digest)
                self.source_hashes["results/live_sources/" + name] = digest
                self.db.execute(f"CREATE TABLE raw_{table} AS FROM read_parquet(?)", [str(folder / name)])
                self.db.execute(f"""CREATE VIEW live.{table} AS SELECT t.* FROM main.raw_{table} t
                                    SEMI JOIN main.selected USING(page_id) WHERE {predicate}""")
            self.db.execute("SET schema='live'")
            self.reference = Reference(self.root, folder)
        except Exception:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, scope="all"):
        when = _instant(at)
        allowed = any(owner == tenant and domain == "wiki" and
                      datetime.fromisoformat(lo) <= when < datetime.fromisoformat(hi)
                      for owner, domain, lo, hi in self.rules)
        if not allowed or tenant not in ("alpha", "beta"):
            verified = allowed == (tenant in ("alpha", "beta"))
            return dict(status="denied", columns=[], rows=[], verified=verified, sql_ms=0.0, snapshot="",
                        verification="tenant_policy", sql_calls=0, scope=scope, scope_size=0, scope_sha256="",
                        reason="no_active_wiki_scope" if verified else "policy_mismatch")
        _require(tool in TOOLS and scope in self.groups, "Unknown daily tool or scope")
        ids = self.groups[scope]
        point, bound = _bindings(tool, params, when, tenant, self.rules)
        self.db.execute("SET VARIABLE cohort = ?", [scope])
        self.db.execute("SET VARIABLE as_of_time = ?", [point])
        start = perf_counter_ns()
        query = self.db.execute(self.queries[tool], bound)
        rows = query.fetchall()
        elapsed = (perf_counter_ns() - start) / 1e6
        check_rows(ENTRIES[tool], query.description, rows)
        expected = self.reference.answers(tool, params, when, ids)
        snapshot = f"wiki-p325-v2/{when.date()}/revision-events-{bisect_right(self.change_times, when)}"
        result = dict(status="ok" if rows else "empty", columns=[col[0] for col in query.description],
                      rows=[list(map(_wire, row)) for row in rows], verified=rows == expected,
                      sql_ms=elapsed, sql_calls=1, snapshot=snapshot, as_of=_wire(point), scope=scope,
                      scope_size=len(ids), scope_sha256=self.scope_hashes[scope],
                      bindings=bound, reference_sha256=_digest(expected), verification="python_input_rows",
                      null_cells=sum(v is None for row in rows for v in row), sql_sha256=self.sql_hashes[tool],
                      executed_sql_sha256=self.executed_sql_hashes[tool],
                      sql_variant="explicit_unknown_length" if tool == SIZE else "original")
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[list(map(_wire, row)) for row in expected])
        return result
