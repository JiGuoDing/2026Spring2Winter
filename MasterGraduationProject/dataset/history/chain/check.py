"""Coordinator-side checks for a nonempty ranking and its ordered second call.

Read only pinned input projections. The verifier never dispatches a tool, reads a
previous replay, or uses the remote result to decide which items belong in a rank.
"""
from array import array
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta
from functools import cache
from heapq import nsmallest
import json

from chain import finance, roster, wiki
from chain.generate import BRANCHES, CAT, OUT, canon, digest
from expanded.wiki import CATALOG, DEFAULT_ROOT, _digest, _wire, duckdb
from live import roster as extension
from live.finance import FIN
from unified import sec
from unified.replay import RULES, require

DAY = timedelta(days=1)
START = date(2025, 1, 17)


def _same(actual, expected, name):
    # Python considers True == 1 and 1.0 == 1. Neither is a valid wire substitution.
    require(canon(actual) == canon(expected), "Incorrect chain " + name)


def _fields(record, **expected):
    for key, value in expected.items():
        _same(record[key], value, key)


@cache
def _objects():
    path = OUT / "objects.json"
    require(digest(path) == json.loads((OUT / "manifest.json").read_bytes())["files"][path.name],
            "Object manifest drift")
    groups = json.loads(path.read_bytes())
    require(groups["filings"] == FIN["groups"], "Filing scope drift")
    return groups


@cache
def _page_scope(key):
    ids = _objects()["wiki"][key]
    return tuple(ids), _digest(ids)


@cache
def _wiki_facts(kind):
    if kind == "original":
        def source(name):
            relative = f"febdays540/{name}.parquet"
            path = DEFAULT_ROOT / relative
            require(digest(path) == CATALOG["source_sha256"][relative], "Daily input drift")
            return str(path)
    else:
        spec = roster if kind == "universe" else extension
        name = "universe" if kind == "universe" else "objects"
        manifest = spec.DEFAULT_ROOT / (name + "_manifest.json")
        require(digest(manifest) == spec.MANIFEST_SHA256, "Daily manifest drift")
        tables = json.loads(manifest.read_bytes())["tables"]

        def source(name):
            path = spec.DEFAULT_ROOT / tables[name]["file"]
            require(digest(path) == tables[name]["sha256"], "Daily input drift")
            return str(path)

    # Compact day vectors avoid a second full executor or a large page-day dict.
    views = defaultdict(lambda: array("q", [-1]) * 41)
    edits = defaultdict(list)
    with duckdb.connect(":memory:", config={"threads": 1}) as db:
        cur = db.execute("SELECT page_id, day_utc, ready, visits FROM read_parquet(?)", [source("traffic")])
        while chunk := cur.fetchmany(8192):
            for page, day, ready, count in chunk:
                j = (day - START).days
                require(0 <= j < 41 and views[page][j] == -1 and count >= 0 and
                        ready == datetime.combine(day + 2*DAY, datetime.min.time()), "Invalid page-day")
                views[page][j] = count
        for page, ts in db.execute("SELECT page_id, ts FROM read_parquet(?)", [source("edits")]).fetchall():
            edits[page].append(ts)
    return dict(views), dict(edits)


@cache
def _revision_times():
    path = "febversions540/versions.parquet"
    require(digest(DEFAULT_ROOT/path) == CATALOG["source_sha256"][path], "Revision ledger drift")
    with duckdb.connect(":memory:", config={"threads": 1}) as db:
        return sorted(ts for ts, in db.execute("SELECT ts FROM read_parquet(?)", [str(DEFAULT_ROOT/path)]).fetchall())


def _wiki(r, first, detail, now):
    obj, p, tool = r["object"], r["params"], detail["tool"]
    width, k = p["width_days"], p["k"]
    require(p.keys() == {"width_days", "k"} and type(width) is int and width in (3, 7)
            and type(k) is int and k in (10, 20), "Unexpected growth parameters")
    stop = now.date() - DAY
    mid, lo = stop - width*DAY, stop - 2*width*DAY
    window = dict(start=str(lo), split=str(mid), stop=str(stop))
    members, scope_hash = _page_scope(obj)
    kind = obj if obj in ("extension", "universe") else "original"
    if kind == "original":
        snap = f"wiki-p325-v2/{now.date()}/revision-events-{bisect_right(_revision_times(), now)}"
    else:
        snap = f"wiki-{obj}-v1/{now.date()}"
    for item in (first, detail):
        _fields(item, scope=obj, scope_size=len(members), scope_sha256=scope_hash,
                snapshot=f"daily/{obj}/{now.date()}", input_snapshot=snap,
                as_of=f"{now.date()}T00:00:00Z", verification="python_input_rows")
    _fields(first, bindings=dict(window, k=k), origin_tenant=r["tenant"])
    views, edits = _wiki_facts(kind)
    begin, end = (lo - START).days, (stop - START).days

    def eligible():
        for page in members:
            if page not in views:
                continue
            values = views[page][begin:end]
            if -1 not in values:
                before, after = sum(values[:width]), sum(values[width:])
                yield [page, before, after, after-before]

    leaders = nsmallest(k, eligible(), key=lambda row: (-row[3], row[0]))
    _same(first["rows"], leaders, "growth rank")
    ids = [row[0] for row in leaders]
    _fields(detail, source_tool="growth_top", source_rows_sha256=first["reference_sha256"],
            sql_sha256=wiki.SQL_HASHES[tool], columns=wiki.COLUMNS[tool],
            bindings=dict(window, page_ids=ids))
    expected = []
    for pos, (page, _, _, delta) in enumerate(leaders, 1):
        values = views[page][begin:end]
        if tool == "wiki_calendar":
            expected.extend([pos, page, str(lo+i*DAY), "prior" if i < width else "recent", n]
                            for i, n in enumerate(values))
        elif tool == "wiki_contribution":
            diffs = [b-a for a, b in zip(values[:width], values[width:], strict=True)]
            peak = max(range(width), key=diffs.__getitem__)
            expected.append([pos, page, str(lo+peak*DAY), str(mid+peak*DAY), diffs[peak],
                             delta-diffs[peak], sum(v > 0 for v in diffs), sum(v < 0 for v in diffs)])
        else:
            times = [t for t in edits.get(page, ()) if lo <= t.date() < stop]
            earlier = sum(t.date() < mid for t in times)
            expected.append([pos, page, earlier, len(times)-earlier, len({t.date() for t in times}),
                             _wire(min(times, default=None)), _wire(max(times, default=None))])
    _same(detail["rows"], expected, "page details")


@cache
def _financial_facts():
    # This loader validates raw fact projections against the audited XML digest.
    reader = sec.Backend(sec.SCRIPTS / "portable_staging")
    try:
        require(reader.source_sha256 == FIN["source"] and reader.rules == RULES, "Filing source drift")
        return reader.data
    finally:
        reader.close()


def _filings(r, first, detail, now):
    obj, p, tool = r["object"], r["params"], detail["tool"]
    require(p.keys() == {"report_day", "k"} and p["report_day"] in ("2023-12-31", "2024-12-31")
            and type(p["k"]) is int and p["k"] in (5, 10), "Unexpected capital parameters")
    members = _objects()["filings"][obj]
    docs, amendments, questions, known = _financial_facts()
    selected = [row for row in docs if (obj == "all" or row[1] in members) and row[4] <= now]
    visible = sorted((a, ready, sorted(t for t in amendments.get(a, ()) if t <= now))
                     for a, _, _, _, ready in selected)
    signature = sec.reference.signature
    portfolio = signature([datetime(2025, 2, 1), obj, members])
    stamp = signature([FIN["source"], portfolio, visible])
    for item in (first, detail):
        _fields(item, snapshot=f"filings-v2/{now.date()}/{stamp}", portfolio=obj,
                portfolio_size=len({row[1] for row in selected}), portfolio_sha256=portfolio,
                visible_reports=len(visible), pending_corrections=sum(bool(v[2]) for v in visible),
                scope_bindings={} if obj == "all" else {"members": members})
    context = dict(tenant=r["tenant"], clock=r["at"])
    _fields(first, verification="python_filing_facts", bindings=dict(context, **p),
            scoped_sql_sha256=FIN["sql" if obj == "all" else "scoped_sql"][first["tool"]])
    ranking, latest = [], {}
    held = {a for a, _, corrections in visible if corrections}
    for a, cik, _, period, ready in selected:
        latest[cik] = max(latest.get(cik, ()), (period, ready, a))
        u, v = (known.get((a, "us-gaap:"+key)) for key in ("AssetsCurrent", "LiabilitiesCurrent"))
        if str(period) == p["report_day"] and a not in held and None not in (u, v):
            ranking.append([cik, a, u, v, u-v])
    ranking.sort(key=lambda row: (-row[4], row[0]))
    ranking = ranking[:p["k"]]
    _same(first["rows"], ranking, "capital rank")
    reports = [row[:2] for row in ranking]
    _fields(detail, verification="ordered_filing_facts", columns=finance.COLUMNS[tool],
            sql_sha256=finance.SQL_HASHES[tool], bindings=dict(context, reports=reports),
            scoped_sql_sha256=(finance.SQL_HASHES if obj == "all" else finance.SCOPED_HASHES)[tool])
    expected = []
    for cik, acc in reports:
        if tool == "filings/balance_for_reports":
            a, b = (known.get((acc, "us-gaap:"+key)) for key in ("Assets", "Liabilities"))
            expected.append([cik, acc, a, b, None if None in (a, b) else a-b])
        else:
            refs = questions.get(acc, ())
            expected.append([cik, acc, latest[cik][-1] == acc, len(refs),
                             sum(n for n, _ in refs), sum(m for _, m in refs)])
    _same(detail["rows"], expected, "report details")


def verify_detail(r, first, detail):
    """Validate a frozen request's nonempty rank and follower or raise ValueError."""
    try:
        path = BRANCHES[r["intent"]]
        domain = "wiki" if path[0] == "growth_top" else "filings"
        _fields(r, scope=domain, mode="daily" if domain == "wiki" else "filings", steps=path)
        now = datetime.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ")
        require(now.isoformat()+"Z" == r["at"] and date(2025, 2, 1) <= now.date() < date(2025, 3, 1)
                and any(t == r["tenant"] and d == domain and datetime.fromisoformat(lo) <= now <
                        datetime.fromisoformat(hi) for t, d, lo, hi in RULES), "Unauthorized chain")
        require(first["host"] in ("local", "gpu04" if domain == "wiki" else "gpu05"), "Wrong host")
        for s, name in zip((first, detail), path, strict=True):
            require(s.get("origin_tenant", r["tenant"]) == r["tenant"] and "error" not in s,
                    "Conflicting tenant or failed step")
            require(type(s["rows"]) is list and s["rows"] and all(type(row) is list for row in s["rows"]),
                    "Expected nonempty ordered rows")
            _fields(s, host=first["host"], tool=name, verified=True, status="ok", sql_calls=1,
                    null_cells=sum(x is None for row in s["rows"] for x in row),
                    reference_sha256=_digest(s["rows"]))
        _fields(first, sql_sha256=CAT[path[0]]["sql_sha256"],
                columns=[c["name"] for c in CAT[path[0]]["outputs"]])
        (_wiki if domain == "wiki" else _filings)(r, first, detail, now)
    except (KeyError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("Malformed chain request or receipt") from exc
