"""One authorized statement per request on the frozen annual-report sample.

DuckDB reads the original file or a verified in-memory copy of its projections.
Reference recomputation, access checks and serialization are outside sql_ms.
The arrival clock is simulated UTC, independent of execution wall time.
"""
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from time import perf_counter_ns

HISTORY = Path(__file__).resolve().parents[1]
SCRIPTS = HISTORY / "business/filings"
RESULTS = HISTORY / "results"
RECEIPT = "eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89"
ORIGINAL = HISTORY / "private/db/finance.duckdb"
CATALOG = HISTORY / "private/db/full_days.duckdb"
CONFIG = {"threads": 1, "memory_limit": "256MB", "max_temp_directory_size": "0B"}
if str(HISTORY) not in sys.path:
    sys.path.insert(0, str(HISTORY))
sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
import duckdb
from business.filings import reference


def _check(condition, detail):
    if not condition:
        raise ValueError("Invalid financial input: " + detail)


def _checked(path, expected):
    data = path.read_bytes()
    _check(hashlib.sha256(data).hexdigest() == expected, str(path))
    return data


def _load_portable(db, folder, manifest):
    names = ("filing", "fact", "question_ref", "amendment", "numeric_fact")
    for name in names:
        path = folder / (name + ".parquet")
        meta = manifest["files"][path.name]
        _checked(path, meta["sha256"])
        if name == "numeric_fact":
            continue  # All eight statements read the source facts, not the materialized view.
        fields = "* exclude(source_xml)" if name == "filing" else "*"
        db.execute(f"CREATE TEMP TABLE {name} AS SELECT {fields} FROM read_parquet(?)", [str(path)])
        count = db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        _check(count == meta["rows"], name + " cardinality")


def _bind(name, params, at, tenant):
    _check(type(tenant) is str and bool(tenant), "tenant")
    _check(type(at) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", at),
           "expected UTC YYYY-MM-DDTHH:MM:SSZ")
    clock = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    allowed = {"working_capital": {"report_day", "k"}, "ranked_evidence": {"report_day", "k"},
               "publication_batches": {"days"}}.get(name, set())
    _check(type(params) is dict and params.keys() <= allowed, "parameters for " + name)
    report_day = params.get("report_day", "2024-12-31")
    _check(type(report_day) is str and str(date.fromisoformat(report_day)) == report_day, "report_day")
    k, days = params.get("k", 5), params.get("days", 7)
    _check(type(k) is int and 0 < k <= 2**31 - 1, "k")
    _check(type(days) is int and 0 < days <= (clock - datetime.min).days, "days")
    return dict(clock=clock, tenant=tenant, report_day=date.fromisoformat(report_day), k=k, days=days)


def _json_cell(value):
    if isinstance(value, datetime):
        return value.isoformat() + "Z"
    if isinstance(value, date):
        return value.isoformat()
    return value  # Retain exact HUGEINT, NULL and BOOLEAN values.


def _columns(description):
    """Preserve both periods of a two-report query even when SQL names coincide."""
    names = [column[0] for column in description]
    return [name if names.count(name) == 1 else
            ("latest_" if names.index(name) == i else "prior_") + name
            for i, name in enumerate(names)]


class Backend:
    """Single-threaded executor. Set portable_dir to the signed Parquet directory if needed."""

    def __init__(self, portable_dir=None):
        if not __debug__:
            raise RuntimeError("The filing reference requires assertions")
        report = json.loads(_checked(RESULTS / "filing_business_v1.json", RECEIPT))["report"]
        pins = report["inputs"]
        _checked(SCRIPTS / "reference.py", pins["reference"])
        source = json.loads(_checked(RESULTS / "filing_source_audit.json", pins["source_receipt"]))
        portable = json.loads(_checked(RESULTS / "finance_portable_v1.json", pins["portable_receipt"]))
        _check(report["remote_and_local_equal"] and portable["source_sha256"] == pins["source"], "receipts")
        self.queries = {}
        self.sql_hashes = {}
        for name, digest in pins["queries"].items():
            sql = (SCRIPTS / (name + ".sql")).read_text(encoding="utf8")
            _check(hashlib.sha256(sql.encode()).hexdigest() == digest, name)
            self.queries["filings/" + name] = sql
            self.sql_hashes["filings/" + name] = digest
        self.rules = report["rules"]
        self.source_sha256 = pins["source"]
        self.portable = portable_dir is not None or not ORIGINAL.exists() or duckdb.__version__ != portable["writer"]
        self.source_hashes = ({name: info["sha256"] for name, info in portable["files"].items()}
                              if self.portable else {"finance.duckdb": self.source_sha256})
        self.source_hashes["filing_business_v1.json"] = RECEIPT
        if not self.portable:
            _checked(ORIGINAL, self.source_sha256)
            with duckdb.connect(str(CATALOG), read_only=True, config=CONFIG) as catalog:
                rows = catalog.execute("""
                    SELECT tenant,scope,strftime(valid_from,'%Y-%m-%d %H:%M:%S'),
                           strftime(valid_until,'%Y-%m-%d %H:%M:%S') FROM policy ORDER BY ALL
                """).fetchall()
                _check([list(row) for row in rows] == self.rules, "authorization rules")
        self.db = duckdb.connect(":memory:" if self.portable else str(ORIGINAL),
                                 read_only=not self.portable, config=CONFIG)
        try:
            if self.portable:
                _load_portable(self.db, Path(portable_dir or SCRIPTS / "portable_staging"), portable)
            reference.install_policy(self.db, self.rules)
            self.data = reference.load(self.db)
            values = sorted((a, tag, v) for (a, tag), v in self.data[-1].items())
            _check(len(values) == source["known"] and reference.signature(values) == source["sha256"],
                   "audited XML values")
        except Exception:
            self.close()
            raise

    def close(self):
        self.db.close()

    def execute(self, tool, params, at, tenant):
        _check(tool in self.queries, "tool")
        name = tool.split("/")[-1]
        args = _bind(name, params, at, tenant)
        clock = args["clock"]
        authorized = any(owner == tenant and scope == "filings" and
                         datetime.fromisoformat(lo) <= clock < datetime.fromisoformat(hi)
                         for owner, scope, lo, hi in self.rules)
        bound = self.db.execute("""
            SELECT count(*) FROM policy WHERE tenant=? AND scope='filings' AND valid_from<=? AND ?<valid_until
        """, [tenant, clock, clock]).fetchone()[0] > 0
        if not authorized or not bound:
            return dict(status="denied", verified=authorized == bound, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if authorized == bound else "policy_mismatch")

        sql = self.queries[tool]
        bindings = {key: args[key] for key in sorted(set(re.findall(r"\$([a-z_]+)", sql)))}
        start = perf_counter_ns()
        cursor = self.db.execute(sql, bindings)
        rows = cursor.fetchall()
        sql_ms = (perf_counter_ns() - start) / 1e6
        columns = _columns(cursor.description)
        # A separate ordered Python calculation. Neither the answer nor the reference
        # is cached or passed to the generator. Compare typed values before encoding.
        expected = reference.answers(self.data, args)[name]
        verified = rows == expected
        docs, amendments = self.data[:2]
        visible = sorted((a, ready, sorted(t for t in amendments[a] if t <= clock))
                         for a, _, _, _, ready in docs if ready <= clock)
        # Every ready timestamp here is midnight UTC. Advancing the day can
        # evict a publication from a rolling lookback without any new release.
        snapshot = f"filings-v1/{clock.date()}/" + reference.signature([self.source_sha256, visible])
        result = dict(status="ok" if rows else "empty", verified=verified, columns=columns,
                      rows=[[_json_cell(cell) for cell in row] for row in rows],
                      sql_ms=sql_ms, sql_calls=1, sql_sha256=self.sql_hashes[tool],
                      verification="python_filing_facts", snapshot=snapshot, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      null_cells=sum(cell is None for row in rows for cell in row),
                      reference_sha256=reference.signature(expected),
                      bindings={key: _json_cell(value) for key, value in bindings.items()})
        if not verified:
            result.update(status="unknown", error="independent_ordered_result_mismatch",
                          expected=[[_json_cell(cell) for cell in row] for row in expected])
        return result
