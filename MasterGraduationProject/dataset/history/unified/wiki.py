"""Read-only Wikimedia tools for the February development workload.

One in-memory DuckDB connection per worker. No text-to-SQL, result cache or
future-dependent change prediction. The reference uses the same signed source
rows and implements the temporal joins and aggregations separately in Python.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter_ns


HISTORY = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = HISTORY / "private" / "unified_wiki"
REPLAY_SHA = "3afc7a9bc8002b16b1c667800699dd69fea8e139e79bd4fd2392bda2850508c9"
ACCESS_SHA = "eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89"
try:
    import duckdb
except ModuleNotFoundError:
    sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
    import duckdb


PARAMETERS = {
    "growth_top": {"width_days", "k"},
    "rank_then_check": {"width_days", "k", "min_edits"},
    "check_then_rank": {"width_days", "k", "min_edits"},
    "long_uncited": {"min_bytes", "k"},
    "ref_distribution": {"threshold"},
}
DAY = timedelta(days=1)
START, END = datetime(2025, 2, 1), datetime(2025, 3, 1)


def _require(ok, detail):
    if not ok:
        raise ValueError(detail)


def _instant(at):
    t = datetime.fromisoformat(at)
    _require(t.tzinfo is not None, "arrival must include a UTC offset")
    moment = t.astimezone(timezone.utc).replace(tzinfo=None)
    _require(START <= moment < END, "outside February 2025 UTC development scope")
    return moment


def _bindings(tool, params, when):
    _require(tool in PARAMETERS and set(params) == PARAMETERS[tool], "unexpected tool or arguments")
    _require(all(type(v) is int and 0 < v < 2**63 for v in params.values()), "positive integers required")
    p = dict(params)
    if "width_days" in p:
        width = p.pop("width_days")
        _require(width in (3, 7), "only audited 3- or 7-day periods are supported")
        # A statistical day is readable 48 hours after that day's UTC start.
        stop = when.date() - DAY
        p.update(start=str(stop - 2*width*DAY), split=str(stop - width*DAY), stop=str(stop))
    return p


def _receipt(name, digest):
    data = (HISTORY / "results" / name).read_bytes()
    _require(sha256(data).hexdigest() == digest, f"receipt drift: {name}")
    return json.loads(data)["report"]


def source_hashes():
    manifest = _receipt("febreplay540.json", REPLAY_SHA)["inputs"]
    return {
        "bizsource420/pages.parquet": manifest["facts"]["pages"]["sha256"],
        "bizsource420/sources.parquet": manifest["facts"]["sources"]["sha256"],
        "febdays540/traffic.parquet": manifest["days"]["traffic"]["sha256"],
        "febdays540/edits.parquet": manifest["days"]["edits"]["sha256"],
        "febversions540/versions.parquet": manifest["versions"],
    }


class Backend:
    """Single-worker executor. root may point to the original phase2_20261225 folder."""

    def __init__(self, root=None):
        self.root = Path(root) if root is not None else DEFAULT_ROOT
        self.source_hashes = source_hashes()
        inputs = _receipt("febreplay540.json", REPLAY_SHA)["inputs"]
        self.sql_hashes = {name: inputs["hashes"][name] for name in PARAMETERS}
        policy = _receipt("filing_business_v1.json", ACCESS_SHA)["rules"]
        self.access = [(owner, datetime.fromisoformat(lo), datetime.fromisoformat(hi))
                       for owner, scope, lo, hi in policy if scope == "wiki"]
        self.queries = {}
        for name, digest in self.sql_hashes.items():
            sql = (HISTORY / "business" / (name + ".sql")).read_text(encoding="utf8")
            _require(sha256(sql.encode()).hexdigest() == digest, f"SQL drift: {name}")
            self.queries[name] = sql
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "256MB",
                                                     "max_temp_directory_size": "0B"})
        try:
            self._load()
        except Exception:
            self.close()
            raise

    def _load(self):
        c = self.db
        for rel, digest in self.source_hashes.items():
            path = self.root / rel
            _require(sha256(path.read_bytes()).hexdigest() == digest, f"input drift: {rel}")
            c.execute(f"CREATE TABLE raw_{path.stem} AS SELECT * FROM read_parquet(?)", [str(path)])
        # The bound instant is UTC, like the input TIMESTAMP columns. Choosing
        # the latest row first is critical: a NULL in a new version supersedes
        # a previously known count; coalescing it would leak the old value.
        c.execute("""
            SET VARIABLE arrival = TIMESTAMP '2025-02-01';
            CREATE VIEW traffic AS SELECT * FROM raw_traffic
                WHERE ready <= getvariable('arrival');
            CREATE VIEW edits AS SELECT * FROM raw_edits
                WHERE ts <= getvariable('arrival');
            CREATE VIEW current_pages AS
                WITH latest AS (
                    SELECT page_id, rev, nbytes, ref_count FROM raw_versions
                    WHERE ts <= getvariable('arrival')
                    QUALIFY row_number() OVER (PARTITION BY page_id ORDER BY ts DESC, rev DESC)=1
                )
                SELECT p.page_id,
                       CASE WHEN v.page_id IS NULL THEN p.rev ELSE v.rev END AS rev,
                       CASE WHEN v.page_id IS NULL THEN p.nbytes ELSE v.nbytes END AS nbytes,
                       CASE WHEN v.page_id IS NULL THEN s.ref_count ELSE v.ref_count END AS ref_count
                FROM raw_pages p LEFT JOIN raw_sources s USING(page_id,rev)
                LEFT JOIN latest v ON p.page_id=v.page_id;
            CREATE VIEW pages AS SELECT page_id,rev,nbytes FROM current_pages;
            CREATE VIEW sources AS SELECT page_id,rev,ref_count FROM current_pages;
        """)
        refs = {(i, rev): n for i, rev, n in c.execute("SELECT page_id,rev,ref_count FROM raw_sources").fetchall()}
        self.opening = {i: (r, b, refs.get((i, r)))
                        for i, r, b in c.execute("SELECT page_id,rev,nbytes FROM raw_pages").fetchall()}
        _require(len(self.opening) == 12596 and sum(v[2] is None for v in self.opening.values()) == 20,
                 "opening roster mismatch")
        self.changes = sorted(c.execute("""
            SELECT ts,rev,page_id,parent,nbytes,ref_count,state FROM raw_versions
        """).fetchall())
        self.change_times = [row[0] for row in self.changes]
        prev = {i: row[0] for i, row in self.opening.items()}
        _require(len(self.changes) == 1233, "missing revisions")
        for ts, rev, i, parent, _, num, status in self.changes:
            _require(START <= ts < END and prev[i] == parent and (num is None) == (status != "known"),
                     f"invalid revision history: {rev}")
            prev[i] = rev
        self.visits = defaultdict(dict)
        for i, d, ready, v in c.execute("SELECT page_id,day_utc,ready,visits FROM raw_traffic").fetchall():
            _require(ready == datetime.combine(d + 2*DAY, datetime.min.time())
                     and i in self.opening and i not in self.visits[d] and v >= 0, "invalid traffic row")
            self.visits[d][i] = v
        _require(set(self.visits) == {date(2025, 1, 17) + j*DAY for j in range(41)}, "missing traffic days")
        self.edits = c.execute("SELECT page_id,ts FROM raw_edits").fetchall()

    def _reference(self, tool, params, when):
        # Rebuild state on each request, including when evaluated out of order.
        current = self.opening.copy()
        for ts, rev, i, _, size, refs, _ in self.changes:
            if ts > when:
                break
            current[i] = (rev, size, refs)
        if tool == "ref_distribution":
            bands = Counter("unknown" if n is None else "zero" if n == 0 else
                            "low" if n < params["threshold"] else "high" for _, _, n in current.values())
            return sorted(bands.items())
        k = params["k"]
        if tool == "long_uncited":
            hits = [(i, r, b) for i, (r, b, n) in current.items() if n == 0 and b >= params["min_bytes"]]
            return sorted(hits, key=lambda v: (-v[2], v[0]))[:k]
        width = params["width_days"]
        # Work backwards from the latest released day instead of reusing the SQL bounds.
        days = [self.visits[when.date() - j*DAY] for j in range(2, 2*width+2)]
        eligible = set(days[0]).intersection(*days[1:])
        growth = []
        for i in eligible:
            later = sum(day[i] for day in days[:width])
            earlier = sum(day[i] for day in days[width:])
            growth.append((i, earlier, later, later-earlier))
        growth.sort(key=lambda v: (-v[3], v[0]))
        if tool == "growth_top":
            return growth[:k]
        edits = Counter(i for i, ts in self.edits if 2 <= (when.date() - ts.date()).days <= width + 1)
        checked = []
        for i, _, _, delta in growth:
            n, refs = edits[i], current[i][2]
            label = ("below" if n < params["min_edits"] else "unknown" if refs is None
                     else "cited" if refs > 0 else "match")
            if tool == "rank_then_check":
                checked.append((i, delta, n, refs, label))
            elif label == "match":
                checked.append((i, delta, n))
            if len(checked) == k:
                break
        return checked

    def execute(self, tool, params, at, tenant):
        when = _instant(at)
        authorized = any(owner == tenant and lo <= when < hi for owner, lo, hi in self.access)
        expected_auth = tenant in ("alpha", "beta")
        if not authorized or not expected_auth:
            return dict(status="denied", columns=[], rows=[], verified=authorized == expected_auth,
                        sql_ms=0.0, snapshot="", verification="tenant_policy", sql_calls=0,
                        reason="no_active_wiki_scope" if authorized == expected_auth else "policy_mismatch")
        bound = _bindings(tool, params, when)
        snapshot = f"wiki-p325-v1/{when.date()}/revision-events-{bisect_right(self.change_times, when)}"
        self.db.execute("SET VARIABLE arrival = ?", [when])
        start = perf_counter_ns()
        q = self.db.execute(self.queries[tool], bound)
        rows = q.fetchall()
        elapsed = (perf_counter_ns()-start) / 1e6
        columns = [col[0] for col in q.description]
        expected = self._reference(tool, params, when)
        result = dict(status="ok" if rows else "empty", columns=columns, rows=[list(row) for row in rows],
                      verified=rows == expected, sql_ms=elapsed, sql_calls=1, snapshot=snapshot,
                      null_cells=sum(cell is None for row in rows for cell in row),
                      reference_sha256=sha256(json.dumps(expected, separators=(",", ":")).encode()).hexdigest(),
                      bindings=bound, verification="python_input_rows", sql_sha256=self.sql_hashes[tool])
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[list(row) for row in expected])
        return result

    def close(self):
        self.db.close()
