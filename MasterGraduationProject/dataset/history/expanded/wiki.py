"""Execute catalogued Wikimedia SQL over verified February and opening facts.

Each worker owns one private DuckDB connection. Object selection precedes
every join, ranking and aggregation. A historical request is still subject
to the tenant's authorization at the time of the request.
"""
from bisect import bisect_right
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns

from business.catalog.contract import bind, check_rows

HISTORY = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = HISTORY / "private" / "unified_wiki"
try:
    import duckdb
except ModuleNotFoundError:
    sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
    import duckdb


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _verified(path, digest):
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == digest, f"Unexpected input digest: {path.name}")
    return data


CATALOG = json.loads(_verified(
    HISTORY / "business/catalog/catalog.json",
    "51d9befb009d7d6703c254f171c1265d2e86a020ebdb96daaeb4a08ec52bcac0"))
ENTRIES = {k: v for k, v in CATALOG["entries"].items() if v["scope"] == "wiki"}
OPENING_FACTS = {"tokens", "cells", "pairs", "edit_size"}
START = datetime(2025, 2, 1)
END = datetime(2025, 3, 1)
DAY = timedelta(days=1)


def profile(tool):
    entry = ENTRIES[tool]
    # The original size-band SQL puts a NULL byte count into the long
    # category. Eight later revisions lack size, so only use the complete
    # opening roster for that question. Topic edges are opening-only too.
    if OPENING_FACTS.intersection(entry["dependencies"]) or tool == "extended/ref_per_size":
        return "opening"
    return "arrival" if "sources" in entry["dependencies"] else "daily"


def _instant(at):
    value = datetime.fromisoformat(at)
    _require(value.tzinfo is not None, "An explicit time zone is required")
    when = value.astimezone(timezone.utc).replace(tzinfo=None)
    _require(START <= when < END, "Arrival outside February 2025 UTC")
    return when


def _wire(value):
    if isinstance(value, datetime):
        return value.isoformat() + "Z"
    if isinstance(value, date):
        return value.isoformat()
    return value


def _digest(data):
    return sha256(json.dumps(data, separators=(",", ":"), default=_wire).encode()).hexdigest()


def _bind(tool, params, when, tenant, rules):
    entry = ENTRIES[tool]
    mode = profile(tool)
    as_of = {"opening": START, "daily": datetime.combine(when.date(), datetime.min.time()),
             "arrival": when}[mode]
    keys = set(entry["inputs"])
    required = keys - {"start", "split", "stop"}
    if "start" in keys:
        required.add("width_days")
    _require(set(params) == required, "Missing or untrusted tool parameter")
    values = dict(params)
    if "width_days" in values:
        width = values.pop("width_days")
        _require(type(width) is int and width in (3, 7), "A half-window is three or seven days")
        stop = as_of.date() - DAY  # day D is available at UTC 00:00 on D+2
        values.update(start=stop - 2 * width * DAY, stop=stop)
        if "split" in keys:
            values["split"] = stop - width * DAY
    # Keep the old catalog intact. Its time_profile describes the earlier
    # audits. The current adapter provides the additional temporal views.
    adapted = dict(entry, time_profile="revision" if mode == "arrival" else mode)
    bound = bind(adapted, values, tenant=tenant, arrival=when, as_of=as_of, rules=rules)
    return as_of, {key: _wire(value) for key, value in bound.items()}


def source_hashes():
    return {rel: digest for rel, digest in CATALOG["source_sha256"].items()
            if not rel.startswith("financePortableV1/")}


class Backend:
    def __init__(self, root=None):
        from expanded.reference import Reference
        from expanded.scopes import wiki_groups

        self.root = DEFAULT_ROOT if root is None else Path(root)
        self.source_hashes = source_hashes()
        policy = "results/filing_business_v1.json"
        self.rules = json.loads(_verified(HISTORY / policy, CATALOG["receipt_sha256"][policy]))["report"]["rules"]
        self.sql_hashes = {k: entry["sql_sha256"] for k, entry in ENTRIES.items()}
        self.queries = {}
        for tool, entry in ENTRIES.items():
            sql = (HISTORY / "business" / entry["sql_file"]).read_text(encoding="utf8")
            _require(sha256(sql.encode()).hexdigest() == self.sql_hashes[tool], f"SQL drift: {tool}")
            self.queries[tool] = sql
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                                     "max_temp_directory_size": "0B"})
        try:
            self._load()
            self._register(wiki_groups(self.root))
            self.reference = Reference(self.root)
        except Exception:
            self.close()
            raise

    def _load(self):
        c = self.db
        for rel, digest in self.source_hashes.items():
            path = self.root / rel
            _verified(path, digest)
            table = ("live_" if rel.startswith("feb") else "initial_") + path.stem
            c.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet(?)", [str(path)])
        self.roster = frozenset(i for i, in c.execute("SELECT page_id FROM initial_pages").fetchall())
        _require(len(self.roster) == 12596, "Wrong opening roster")
        self.change_times = [t for t, in c.execute("SELECT ts FROM live_versions ORDER BY ts").fetchall()]
        _require(len(self.change_times) == 1233 and START <= self.change_times[0]
                 and self.change_times[-1] < END, "Wrong revision coverage")
        _require(c.execute("""
            SELECT count(DISTINCT day_utc), min(day_utc), max(day_utc),
                   count(*) FILTER (WHERE ready IS DISTINCT FROM day_utc + INTERVAL '2 days')
            FROM live_traffic
        """).fetchone() == (41, date(2025, 1, 17), date(2025, 2, 26), 0), "Invalid release calendar")

    def _register(self, groups):
        c = self.db
        _require("all" in groups, "Missing all-pages scope")
        c.execute("CREATE TABLE members(group_name VARCHAR, page_id BIGINT)")
        self.groups = {}
        self.scope_hashes = {}
        for key, ids in groups.items():
            selected = sorted(self.roster) if key == "all" and ids is None else list(ids)
            _require(selected and all(type(i) is int for i in selected)
                     and selected == sorted(set(selected)) and set(selected) <= self.roster,
                     f"Invalid page set: {key}")
            self.groups[key] = frozenset(selected)
            _require(key != "all" or self.groups[key] == self.roster, "Incomplete all-pages scope")
            self.scope_hashes[key] = _digest(selected)
            c.execute("INSERT INTO members SELECT ?, unnest(?::BIGINT[])", [key, selected])
        c.execute("""
            SET VARIABLE cohort = 'all';
            SET VARIABLE as_of_time = TIMESTAMP '2025-02-01';
            CREATE SCHEMA opening;
            CREATE SCHEMA live;
            CREATE VIEW selected AS SELECT page_id FROM members WHERE group_name=getvariable('cohort');
        """)
        for name in ("traffic", "edits", "pages", "sources", "tokens", "cells", "pairs", "edit_size"):
            c.execute(f"""CREATE VIEW opening.{name} AS SELECT t.* FROM main.initial_{name} t
                          SEMI JOIN main.selected USING (page_id)""")
        # Keep the opening title for cohort/prefix questions. A new revision
        # with missing evidence must override the old references and size.
        c.execute("""
            CREATE VIEW live.traffic AS SELECT t.* FROM main.live_traffic t
                SEMI JOIN main.selected USING(page_id) WHERE ready <= getvariable('as_of_time');
            CREATE VIEW live.edits AS SELECT e.* FROM main.live_edits e
                SEMI JOIN main.selected USING(page_id) WHERE ts <= getvariable('as_of_time');
            CREATE VIEW live.current_pages AS
                WITH latest AS (
                    SELECT page_id, rev, nbytes, ref_count FROM main.live_versions
                    WHERE ts <= getvariable('as_of_time')
                    QUALIFY row_number() OVER (PARTITION BY page_id ORDER BY ts DESC, rev DESC)=1
                )
                SELECT p.page_id, p.title,
                       CASE WHEN v.page_id IS NULL THEN p.rev ELSE v.rev END AS rev,
                       CASE WHEN v.page_id IS NULL THEN p.nbytes ELSE v.nbytes END AS nbytes,
                       CASE WHEN v.page_id IS NULL THEN s.ref_count ELSE v.ref_count END AS ref_count
                FROM opening.pages p LEFT JOIN main.initial_sources s USING(page_id,rev)
                LEFT JOIN latest v ON p.page_id=v.page_id;
            CREATE VIEW live.pages AS SELECT page_id,title,rev,nbytes FROM live.current_pages;
            CREATE VIEW live.sources AS SELECT page_id,rev,ref_count FROM live.current_pages;
        """)

    def execute(self, tool, params, at, tenant, scope="all"):
        when = _instant(at)
        allowed = any(owner == tenant and domain == "wiki"
                      and datetime.fromisoformat(lo) <= when < datetime.fromisoformat(hi)
                      for owner, domain, lo, hi in self.rules)
        if not allowed or tenant not in ("alpha", "beta"):
            verified = allowed == (tenant in ("alpha", "beta"))
            return dict(status="denied", columns=[], rows=[], verified=verified, sql_ms=0.0,
                        snapshot="", verification="tenant_policy", sql_calls=0, scope=scope,
                        scope_size=0, scope_sha256="", reason="no_active_wiki_scope" if verified
                        else "policy_mismatch")
        _require(tool in ENTRIES and scope in self.groups, "Unknown tool or Wiki page set")
        ids = self.groups[scope]
        as_of, bound = _bind(tool, params, when, tenant, self.rules)
        snapshot = f"wiki-p325-v2/{when.date()}/revision-events-{bisect_right(self.change_times, when)}"
        self.db.execute("SET schema='opening'" if profile(tool) == "opening" else "SET schema='live'")
        self.db.execute("SET VARIABLE cohort = ?", [scope])
        self.db.execute("SET VARIABLE as_of_time = ?", [as_of])
        start = perf_counter_ns()
        query = self.db.execute(self.queries[tool], bound)
        rows = query.fetchall()
        elapsed = (perf_counter_ns() - start) / 1e6
        check_rows(ENTRIES[tool], query.description, rows)
        expected = self.reference.answers(tool, bound, at, ids)
        result = dict(status="ok" if rows else "empty", columns=[x[0] for x in query.description],
                      rows=[list(map(_wire, row)) for row in rows], verified=rows == expected,
                      sql_ms=elapsed, sql_calls=1, snapshot=snapshot, as_of=_wire(as_of),
                      scope=scope, scope_size=len(ids), scope_sha256=self.scope_hashes[scope],
                      null_cells=sum(v is None for row in rows for v in row),
                      reference_sha256=_digest(expected), bindings=bound, verification="python_input_rows",
                      sql_sha256=self.sql_hashes[tool])
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[list(map(_wire, row)) for row in expected])
        return result

    def close(self):
        self.db.close()
