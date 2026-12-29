"""Daily queries over one signed 50,000-page extension. No text or graph tools.

Run from dataset/history. This adapter uses the original catalog SQL, with
a separate Python reducer reading the same three inputs through a fresh
decoder. No SQL results or executor views are available to the reducer.
"""
from collections import defaultdict
from datetime import date, datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns
import json

from business.catalog.contract import check_rows
from expanded.wiki import (CATALOG, DAY, ENTRIES as WIKI, HISTORY, _bind, _digest,
                           _instant, _require, _verified, _wire, duckdb, profile)
from expanded.reference import Reference as WikiReference, ROLLING, AUDIENCE_DAILY

DEFAULT_ROOT = HISTORY / "results/live_sources"
MANIFEST_SHA256 = "6fa9c5545717783fda542a307a639404deb95f3ebb702a1f086f1378a5d4a8cc"
ENTRIES = {name: spec for name, spec in WIKI.items() if profile(name) == "daily"}
SCOPE = "extension"
SIZE = 50_000
SCHEMAS = {
    "pages": (("page_id", "BIGINT"), ("title", "VARCHAR"), ("rev", "BIGINT"),
              ("nbytes", "BIGINT"), ("body", "VARCHAR"), ("evidence", "VARCHAR")),
    "traffic": (("page_id", "BIGINT"), ("day_utc", "DATE"), ("ready", "TIMESTAMP"),
                ("visits", "BIGINT")),
    "edits": (("page_id", "BIGINT"), ("rev", "BIGINT"), ("ts", "TIMESTAMP"),
              ("parent", "BIGINT")),
}
_REQUIRE_TOOLS = {"prefix_roots", "edit_days", "repeat_edits", "repeat_leaders", "growth_top",
                  "extended/first_seen", "extended/leader_edits", "extended/peak_day"}
_REQUIRE_TOOLS.update("rolling/" + k for k in ROLLING)
_REQUIRE_TOOLS.update("audience/" + k for k in AUDIENCE_DAILY)
_require(set(ENTRIES) == _REQUIRE_TOOLS and len(ENTRIES) == 20, "Daily tool set changed")


def _read_inputs(folder):
    raw = _verified(folder / "objects_manifest.json", MANIFEST_SHA256)
    manifest = json.loads(raw)
    _require(manifest["snapshot"] == "2025-02-01T00:00:00Z", "Unrecognized roster date")
    _require(set(manifest["tables"]) == set(SCHEMAS), "Incorrect object projection")
    paths = {}
    pins = {"objects_manifest.json": MANIFEST_SHA256}
    for name, spec in manifest["tables"].items():
        filename = f"objects_{name}.parquet"
        _require(spec["file"] == filename, "Unexpected object name")
        path = folder / filename
        with path.open("rb") as src:
            digest = sha256()
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(chunk)
        _require(digest.hexdigest() == spec["sha256"], f"Digest mismatch in {filename}")
        pins[filename] = spec["sha256"]
        paths[name] = str(path)
    return manifest, paths, pins


def _roots(edits, titles, start, stop, prefix):
    # NULL is an unknown parent. Only an explicit numeric zero qualifies.
    matched = [(ts, page, rev) for page, rev, ts, parent in edits
               if parent == 0 and start <= ts.date() < stop and titles[page].startswith(prefix)]
    return [(page, rev, ts.isoformat(timespec="seconds")) for ts, page, rev in sorted(matched)]


class Reference(WikiReference):
    """Reuse only the calendar and daily reducers, never the opening corpus."""
    def __init__(self, paths, ids):
        self.ids = ids
        self.visits = defaultdict(dict)
        with duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "128MB"}) as decoder:
            def read(name, columns):
                result = decoder.execute(f"SELECT {columns} FROM read_parquet(?)", [paths[name]])
                while chunk := result.fetchmany(8192):
                    yield from chunk
            self.titles = dict(read("pages", "page_id,title"))
            _require(self.titles.keys() == ids, "Reference page set mismatch")
            self.edits = list(read("edits", "page_id,rev,ts,parent"))
            for page, day, ready, count in read("traffic", "page_id,day_utc,ready,visits"):
                _require(page in ids and page not in self.visits[day] and count >= 0 and
                         ready == datetime.combine(day + 2 * DAY, datetime.min.time()),
                         "Invalid release or duplicate page-day")
                self.visits[day][page] = count

        # The parent builds dictionaries of different scopes. Only one scope
        # exists here, so no second per-day copy of the traffic is necessary.
        self._rolling = lru_cache(maxsize=8)(self._daily_answers)
        self._complete = lru_cache(maxsize=4)(self._growth)
        self._ordered = lru_cache(maxsize=64)(self._compute)
        self._leaders = lru_cache(maxsize=64)(self._leader_rows)

    def close(self):
        for cached in (self._rolling, self._complete, self._ordered, self._leaders):
            cached.cache_clear()
        self.visits.clear()
        self.titles.clear()
        self.edits.clear()

    def scope(self, ids):
        _require(ids == self.ids, "Invalid reference scope")
        return self

    def answers(self, tool, params, at, ids):
        _require(tool in ENTRIES and ids == self.ids, "Outside reference contract")
        return super().answers(tool, params, at, ids)

    def _leader_rows(self, day):
        return sorted(self.visits.get(day, {}).items(), key=lambda r: (-r[1], r[0]))

    def _compute(self, ids, tool, args, version):
        # The generic reducer also computes unrelated source and link metrics.
        # These four reductions need neither, including when no edit is present.
        if tool not in {"prefix_roots", "edit_days", "repeat_edits", "repeat_leaders"}:
            return super()._compute(ids, tool, args, version)
        p = dict(args)
        start, stop = date.fromisoformat(p["start"]), date.fromisoformat(p["stop"])
        days = [start + j * DAY for j in range((stop-start).days)]
        if tool == "prefix_roots":
            return _roots(self.edits, self.titles, start, stop, p["prefix"])
        if tool == "repeat_leaders":
            ranks = defaultdict(list)
            for d in days:
                for rank, (page, _) in enumerate(self._leader_rows(d)[:p["k"]], 1):
                    ranks[page].append(rank)
            return sorted(((i, len(r), min(r)) for i, r in ranks.items() if len(r) >= p["min_days"]),
                          key=lambda r: (-r[1], r[2], r[0]))
        if tool == "edit_days":
            daily = {d: [] for d in days}
            for page, _, ts, _ in self.edits:
                if ts.date() in daily:
                    daily[ts.date()].append(page)
            return [(str(d), len(set(pages)), len(pages)) for d, pages in daily.items()]
        active = defaultdict(list)
        for page, _, ts, _ in self.edits:
            if start <= ts.date() < stop:
                active[page].append(ts.date())
        totals = [(i, len(set(ds)), len(ds)) for i, ds in active.items()]
        return sorted((r for r in totals if r[1] >= p["min_days"]), key=lambda r: (-r[1], -r[2], r[0]))


class Backend:
    def __init__(self, root=None):
        self.root = DEFAULT_ROOT if root is None else Path(root)
        if (self.root / "results/live_sources/objects_manifest.json").is_file():
            self.root = self.root / "results/live_sources"
        self.manifest, paths, self.source_hashes = _read_inputs(self.root)
        policy = "results/filing_business_v1.json"
        self.rules = json.loads(_verified(HISTORY / policy, CATALOG["receipt_sha256"][policy]))["report"]["rules"]
        self.sql_hashes = {name: spec["sql_sha256"] for name, spec in ENTRIES.items()}
        self.queries = {}
        for name, entry in ENTRIES.items():
            sql = (HISTORY / "business" / entry["sql_file"]).read_text(encoding="utf8")
            _require(sha256(sql.encode()).hexdigest() == self.sql_hashes[name], f"SQL drift: {name}")
            self.queries[name] = sql
        self.db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "512MB",
                                                     "max_temp_directory_size": "0B"})
        self.reference = None
        try:
            self._load(paths)
            self.reference = Reference(paths, self.roster)
        except Exception:
            self.close()
            raise

    def _load(self, paths):
        c = self.db
        def one(sql):
            return c.execute(sql).fetchone()
        for name, path in paths.items():
            c.execute(f"CREATE TABLE raw_{name} AS FROM read_parquet(?)", [path])
            schema = tuple((col[0], col[1]) for col in c.execute(f"DESCRIBE raw_{name}").fetchall())
            _require(schema == SCHEMAS[name], f"Unexpected schema: {name}")
            _require(one(f"SELECT count(*) FROM raw_{name}")[0] == self.manifest["tables"][name]["rows"],
                     f"Incorrect row count: {name}")
        _require(one("""SELECT count(*),count(DISTINCT page_id),count(title),
                   count(*) FILTER (WHERE page_id<=0 OR rev IS NULL OR rev<=0 OR nbytes IS NULL OR nbytes<0
                                     OR page_id BETWEEN 57290653 AND 57354113
                                     OR body IS NULL OR evidence IS NULL) FROM raw_pages""") == (SIZE, SIZE, SIZE, 0),
                 "Invalid page roster")
        self.roster = frozenset(i for i, in c.execute("SELECT page_id FROM raw_pages").fetchall())
        self.groups = {SCOPE: self.roster}
        ids = sorted(self.roster)
        self.scope_hashes = {SCOPE: _digest(ids)}
        lines = "".join(f"{i}\n" for i in ids)
        _require(self.manifest["id_list_sha256"] == sha256(lines.encode()).hexdigest(), "Incorrect ID digest")
        for table in ("raw_traffic", "raw_edits"):
            _require(one(f"SELECT count(*) FROM {table} ANTI JOIN raw_pages USING(page_id)") == (0,),
                     f"Out-of-scope rows in {table}")
        _require(one("""SELECT count(DISTINCT day_utc),min(day_utc),max(day_utc),
                   count(*) FILTER (WHERE day_utc IS NULL OR ready IS DISTINCT FROM day_utc+INTERVAL '2 days'
                                     OR visits IS NULL OR visits<0) FROM raw_traffic""") ==
                 (41, date(2025, 1, 17), date(2025, 2, 26), 0), "Invalid daily facts")
        _require(one("""SELECT count(*)-count(DISTINCT rev), count(*) FILTER (
                     WHERE ts IS NULL OR ts < TIMESTAMP '2025-01-17' OR ts >= TIMESTAMP '2025-03-01'
                     OR rev<=0 OR parent < 0 OR ts <> date_trunc('second',ts)) FROM raw_edits""") == (0, 0),
                 "Invalid edit history")
        c.execute("""
            SET VARIABLE as_of_time = TIMESTAMP '2025-02-01';
            CREATE VIEW pages AS SELECT page_id, title FROM raw_pages;
            CREATE VIEW traffic AS SELECT * FROM raw_traffic WHERE ready<=getvariable('as_of_time');
            CREATE VIEW edits AS SELECT * FROM raw_edits WHERE ts<getvariable('as_of_time');
        """)

    def execute(self, tool, params, at, tenant, scope=SCOPE):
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
        _require(tool in ENTRIES and scope == SCOPE, "Unknown daily tool or extension scope")
        as_of, bound = _bind(tool, params, when, tenant, self.rules)
        self.db.execute("SET VARIABLE as_of_time = ?", [as_of])
        start = perf_counter_ns()
        query = self.db.execute(self.queries[tool], bound)
        rows = query.fetchall()
        elapsed = (perf_counter_ns() - start) / 1e6
        check_rows(ENTRIES[tool], query.description, rows)
        expected = self.reference.answers(tool, bound, at, self.roster)
        result = dict(status="ok" if rows else "empty", columns=[x[0] for x in query.description],
                      rows=[list(map(_wire, row)) for row in rows], verified=rows == expected,
                      sql_ms=elapsed, sql_calls=1, snapshot=f"wiki-extension-v1/{as_of.date()}",
                      as_of=_wire(as_of), scope=scope, scope_size=SIZE, scope_sha256=self.scope_hashes[SCOPE],
                      null_cells=sum(v is None for row in rows for v in row),
                      reference_sha256=_digest(expected), bindings=bound, verification="python_input_rows",
                      sql_sha256=self.sql_hashes[tool])
        if not result["verified"]:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[list(map(_wire, row)) for row in expected])
        return result

    def close(self):
        if self.reference is not None:
            self.reference.close()
        self.db.close()
