"""Independent coordinator checks for the nine rank-dependent requests.

Only immutable observations and ordered reference ranks are memoized. Every
receipt, including one with a previously checked rank, is checked in full.
"""
from array import array
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime
from functools import cache, lru_cache
from heapq import nsmallest
from itertools import groupby

from chain import check as prior
from chain.check import CAT, DAY, FIN, RULES, START, _digest, _fields, _same, _wire, duckdb, require
from scale import finance, roster, wiki
from scale.generate import BRANCHES, OUT, data, digest

PAGE_COLUMNS = prior.wiki.COLUMNS | wiki.COLUMNS
PAGE_SQL = prior.wiki.SQL_HASHES | wiki.SQL_HASHES


@cache
def _new_ids():
    path = OUT / "objects.json"
    require(digest(path) == data(OUT / "manifest.json")["files"][path.name], "Changed scale roster")
    groups = data(path)
    ids = groups["wiki"].pop("cohort")
    require(groups["wiki"] == prior._objects()["wiki"] and groups["filings"] == FIN["groups"],
            "Inherited roster drift")
    return tuple(ids)


@cache
def _cohort():
    """Decode the new signed rows once, independently of the SQL worker."""
    manifest, paths, _ = roster._inputs(roster.DEFAULT_ROOT)
    with duckdb.connect(":memory:", config={"threads": 1}) as db:
        ids = tuple(sorted(i for i, in db.execute("SELECT page_id FROM read_parquet(?)",
                                                  [paths["pages"]]).fetchall()))
        require(len(ids) == len(set(ids)) == roster.SIZE and ids == _new_ids(), "Invalid cohort")
        for key in ("all", "extension", "universe"):
            require(set(prior._page_scope(key)[0]).isdisjoint(ids), "Overlapping cohort")
        # -1 is a missing observation. Recorded zero is a valid view count.
        views = {i: array("q", [-1]) * 41 for i in ids}
        cursor = db.execute("SELECT page_id, day_utc, ready, visits FROM read_parquet(?)", [paths["traffic"]])
        while part := cursor.fetchmany(8192):
            for page, day, ready, n in part:
                j = (day - START).days
                require(page in views and 0 <= j < 41 and views[page][j] == -1 and n >= 0
                        and ready == datetime.combine(day + 2*DAY, datetime.min.time()), "Invalid day")
                views[page][j] = n
        edits = defaultdict(list)
        for page, ts in db.execute("SELECT page_id, ts FROM read_parquet(?)", [paths["edits"]]).fetchall():
            require(page in views, "Revision outside cohort")
            edits[page].append(ts)
    require(manifest["tables"]["pages"]["rows"] == len(ids), "Unexpected cohort membership")
    return (ids, _digest(ids)), (views, dict(edits))


def _inputs(obj):
    if obj == "cohort":
        return _cohort()
    kind = obj if obj in ("extension", "universe") else "original"
    return prior._page_scope(obj), prior._wiki_facts(kind)


@lru_cache(maxsize=560)
def _leaders(obj, stop, width):
    """Ten lists, 28 release days and two windows, with at most 20 rows per key.

    The two authorized tenants see the same frozen public observations. Access
    and the tenant of the parent receipt are still checked on each request.
    """
    (members, _), (views, _) = _inputs(obj)
    hi = (stop - START).days
    lo = hi - width*2
    require(0 <= lo < hi <= 41, "Unreleased day")

    def eligible():
        for i in members:
            if i not in views:
                continue
            counts = views[i][lo:hi]
            if -1 not in counts:
                before, after = sum(counts[:width]), sum(counts[width:])
                yield i, before, after, after-before

    return tuple(nsmallest(20, eligible(), key=lambda row: (-row[3], row[0])))


def _page_values(tool, lo, mid, stop, counts, times):
    width = (mid-lo).days
    gain = [b-a for a, b in zip(counts[:width], counts[width:], strict=True)]
    if tool == "wiki_calendar":
        return [[str(lo+j*DAY), "prior" if j < width else "recent", n] for j, n in enumerate(counts)]
    if tool == "wiki_contribution":
        peak = gain.index(max(gain))
        return [[str(lo+peak*DAY), str(mid+peak*DAY), gain[peak], sum(gain)-gain[peak],
                 sum(n > 0 for n in gain), sum(n < 0 for n in gain)]]
    if tool == "wiki_streak":
        # Strictly positive runs only. max returns the first run on a length tie.
        runs = (list(g) for positive, g in groupby(enumerate(gain), lambda v: v[1] > 0) if positive)
        best = max(runs, key=len, default=[])
        if not best:
            return [[None, None, 0, 0]]
        return [[str(mid+best[0][0]*DAY), str(mid+best[-1][0]*DAY), len(best), sum(n for _, n in best)]]
    visible = [ts for ts in times if lo <= ts.date() < stop]
    days = {ts.date() for ts in visible}
    if tool == "wiki_edits":
        before = sum(ts.date() < mid for ts in visible)
        return [[before, len(visible)-before, len(days), _wire(min(visible, default=None)),
                 _wire(max(visible, default=None))]]
    require(tool == "wiki_edit_overlap", "Unknown page consumer")
    edited, other = [], []
    for j, n in enumerate(gain):
        (edited if mid+j*DAY in days else other).append(n)
    return [[len(edited), sum(n > 0 for n in edited), len(other),
             sum(edited) if edited else None, sum(other) if other else None]]


def _wiki(r, first, detail, now):
    obj, p, tool = r["object"], r["params"], detail["tool"]
    width, k = p["width_days"], p["k"]
    require(p.keys() == {"k", "width_days"} and type(k) is int and k in (10, 20)
            and type(width) is int and width in (3, 7), "Invalid ranking slots")
    stop = now.date()-DAY
    lo, mid = stop-2*width*DAY, stop-width*DAY
    window = dict(start=str(lo), split=str(mid), stop=str(stop))
    _fields(first, bindings=dict(window, k=k), origin_tenant=r["tenant"])
    (ids, h), (views, edits) = _inputs(obj)
    source = (f"wiki-{obj}-v1/{now.date()}" if obj in ("extension", "universe", "cohort")
              else f"wiki-p325-v2/{now.date()}/revision-events-{bisect_right(prior._revision_times(), now)}")
    for step in (first, detail):
        _fields(step, scope=obj, scope_size=len(ids), scope_sha256=h, snapshot=f"daily/{obj}/{now.date()}",
                input_snapshot=source, as_of=f"{now.date()}T00:00:00Z", verification="python_input_rows")
    rank = _leaders(obj, stop, width)[:k]
    _same(first["rows"], rank, "growth rank")
    pages = [row[0] for row in rank]
    _fields(detail, source_tool="growth_top", source_rows_sha256=first["reference_sha256"],
            sql_sha256=PAGE_SQL[tool], columns=PAGE_COLUMNS[tool], bindings=dict(window, page_ids=pages))
    expected = []
    for pos, page in enumerate(pages, 1):
        counts = views[page][(lo-START).days:(stop-START).days]
        values = _page_values(tool, lo, mid, stop, counts, edits.get(page, ()))
        expected.extend([pos, page, *row] for row in values)
    _same(detail["rows"], expected, "page details")


def _report_values(tool, rank, selected, held, known):
    """Find the immediate predecessor before inspecting any amounts."""
    reports = defaultdict(list)
    for acc, cik, _, period, ready in selected:
        reports[cik].append((period, ready, acc))
    for rows in reports.values():
        rows.sort(reverse=True)

    def value(acc, field):
        return None if acc is None or acc in held else known.get((acc, "us-gaap:"+field))

    def ratio(n, d):
        return [n, d] if n is not None and d is not None and d > 0 else [None, None]

    expected = []
    for cik, acc, ca, cl, wc in rank:
        if tool == "filings/liquidity_for_reports":
            expected.append([cik, acc, *ratio(wc, value(acc, "Assets")), *ratio(cl, value(acc, "Liabilities"))])
            continue
        require(tool == "filings/capital_change_for_reports", "Unknown filing consumer")
        indexed = reports[cik]
        end = next(d for d, _, a in indexed if a == acc)
        when, earlier = next(((str(d), a) for d, _, a in indexed if d < end), (None, None))
        u, v = value(earlier, "AssetsCurrent"), value(earlier, "LiabilitiesCurrent")
        da, dl = None if u is None else ca-u, None if v is None else cl-v
        expected.append([cik, acc, earlier, when, da, dl, None if None in (da, dl) else da-dl])
    return expected


def _finance(r, first, detail, now):
    p, obj, tool = r["params"], r["object"], detail["tool"]
    require(p.keys() == {"report_day", "k"} and p["report_day"] in ("2023-12-31", "2024-12-31")
            and type(p["k"]) is int and p["k"] in (5, 10), "Invalid report parameters")
    docs, corrections, _, known = prior._financial_facts()
    members = prior._objects()["filings"][obj]
    selected = [doc for doc in docs if doc[4] <= now and (obj == "all" or doc[1] in members)]
    visible = sorted((a, ready, sorted(t for t in corrections.get(a, ()) if t <= now))
                     for a, _, _, _, ready in selected)
    held = {a for a, _, times in visible if times}
    signature = prior.sec.reference.signature
    portfolio = signature([datetime(2025, 2, 1), obj, members])
    token = signature([FIN["source"], portfolio, visible])
    for s in (first, detail):
        _fields(s, portfolio=obj, portfolio_size=len({doc[1] for doc in selected}), portfolio_sha256=portfolio,
                snapshot=f"filings-v2/{now.date()}/{token}", visible_reports=len(visible),
                pending_corrections=len(held), scope_bindings={} if obj == "all" else {"members": members})
    args = dict(tenant=r["tenant"], clock=r["at"])
    _fields(first, bindings=dict(args, **p), verification="python_filing_facts",
            scoped_sql_sha256=FIN["sql" if obj == "all" else "scoped_sql"][first["tool"]])
    ranking = []
    for a, cik, _, period, _ in selected:
        if a in held or str(period) != p["report_day"]:
            continue
        ca, cl = known.get((a, "us-gaap:AssetsCurrent")), known.get((a, "us-gaap:LiabilitiesCurrent"))
        if None not in (ca, cl):
            ranking.append([cik, a, ca, cl, ca-cl])
    ranking = sorted(ranking, key=lambda row: (-row[4], row[0]))[:p["k"]]
    _same(first["rows"], ranking, "working capital order")
    _fields(detail, bindings=dict(args, reports=[row[:2] for row in ranking]),
            verification="ordered_liquidity_facts", columns=finance.COLUMNS[tool],
            sql_sha256=finance.SQL_HASHES[tool],
            scoped_sql_sha256=(finance.SQL_HASHES if obj == "all" else finance.SCOPED_HASHES)[tool])
    _same(detail["rows"], _report_values(tool, ranking, selected, held, known), "financial details")


def verify_detail(r, first, detail):
    """Check two actual nonempty receipts against a frozen row. Raise ValueError on disagreement."""
    try:
        _new_ids()
        path = BRANCHES[r["intent"]]
        if path[1] in prior.finance.TOOLS:
            return prior.verify_detail(r, first, detail)
        domain = "wiki" if path[0] == "growth_top" else "filings"
        _fields(r, scope=domain, steps=path, mode="daily" if domain == "wiki" else "filings")
        now = datetime.strptime(r["at"], "%Y-%m-%dT%H:%M:%SZ")
        require(now.isoformat()+"Z" == r["at"] and date(2025, 2, 1) <= now.date() < date(2025, 3, 1)
                and any(t == r["tenant"] and scope == domain
                        and datetime.fromisoformat(lo) <= now < datetime.fromisoformat(hi)
                        for t, scope, lo, hi in RULES), "Inactive permission")
        require(first["host"] in ("local", "gpu04" if domain == "wiki" else "gpu05"), "Unexpected host")
        for s, name in zip((first, detail), path, strict=True):
            require(s.get("origin_tenant", r["tenant"]) == r["tenant"] and "error" not in s,
                    "Unexpected tenant or execution error")
            rows = s["rows"]
            require(type(rows) is list and rows and all(type(row) is list for row in rows), "Expected rows")
            _fields(s, host=first["host"], tool=name, status="ok", sql_calls=1, verified=True,
                    reference_sha256=_digest(rows), null_cells=sum(x is None for row in rows for x in row))
        _fields(first, sql_sha256=CAT[path[0]]["sql_sha256"],
                columns=[c["name"] for c in CAT[path[0]]["outputs"]])
        (_wiki if domain == "wiki" else _finance)(r, first, detail, now)
    except (KeyError, IndexError, TypeError, OverflowError, StopIteration) as exc:
        raise ValueError("Malformed ranking or detail") from exc
