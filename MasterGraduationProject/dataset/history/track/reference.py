"""Verify two tracking receipts from checked page-day and filing facts.

Only read the published observations, opening rosters and permissions. No
ranking or follower SQL, saved workload reply, or output-driven selection.
"""
from datetime import datetime
from functools import lru_cache
from chain import check as facts
from continuation import finance, wiki
from expanded.scopes import WIKI
from unified.replay import require

DAY = facts.DAY
OPENING = datetime(2025, 2, 1)
END = datetime(2025, 3, 1)


def _allowed(tenant, domain, instant):
    return any(t == tenant and d == domain and datetime.fromisoformat(a) <= instant < datetime.fromisoformat(b)
               for t, d, a, b in facts.RULES)


@lru_cache(maxsize=24)
def _board(scope, stop, width):
    """Rank all members with observations in both windows, including recorded zeros."""
    members, _ = facts._page_scope(scope)
    visits, _ = facts._wiki_facts("original")
    end = (stop - facts.START).days
    begin = end - 2 * width
    require(0 <= begin < end <= 41, "Page-day window outside the version")
    ranking = []
    for pid in members:
        if pid not in visits:
            continue
        segment = visits[pid][begin:end]
        if -1 in segment:
            continue
        a, b = sum(segment[:width]), sum(segment[width:])
        ranking.append((pid, a, b, b-a))
    ranking.sort(key=lambda r: (-r[3], r[0]))
    return tuple(ranking), {r[0]: (i, r[3]) for i, r in enumerate(ranking, 1)}


def _pages(scope, params, now, tenant):
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    previous = day - DAY
    require(previous >= OPENING and scope in WIKI and set(params) == {"k", "width_days"}
            and type(params["width_days"]) is int and params["width_days"] in (3, 7), "Page scope or slots")
    require(all(_allowed(tenant, "wiki", t) for t in (day, previous)), "Missing page permission")
    k, width = params["k"], params["width_days"]
    snapshots = [f"daily/{scope}/{t.date()}" for t in (previous, day)]
    # Data for day D are released at D+2, so both stops are exclusive.
    stop = day.date() - DAY
    first = _board(scope, stop-DAY, width)[0][:k]
    if not first:
        return first, [], snapshots[:1]
    current, positions = _board(scope, stop, width)
    cutoff = current[k-1] if len(current) >= k else None
    visits, _ = facts._wiki_facts("original")
    incoming = (stop - facts.START).days - 1
    second = []
    for i, (pid, _, _, old) in enumerate(first, 1):
        series = visits[pid]
        dropped, crossed, added = (series[j] for j in (incoming-2*width, incoming-width, incoming))
        rank, gain = positions.get(pid, (None, None))
        if added == -1:
            require(rank is None, "Ranked despite missing visits")
            change, status, added = None, "missing_new_day", None
        else:
            require(rank is not None and gain-old == dropped-2*crossed+added, "Rolling-window arithmetic")
            change, status = gain-old, "retained" if rank <= k else "below_cut"
        second.append([i, pid, old, dropped, crossed, added, change, gain, rank, len(current),
                       cutoff[0] if cutoff else None, cutoff[3] if cutoff else None, status])
    return first, second, snapshots


def _filings(scope, params, now):
    require(set(params) == {"k", "report_day"} and params["report_day"] == "2023-12-31", "Year-end pairing")
    k = params["k"]
    members = facts._objects()["filings"][scope]
    docs, amendments, _, known = facts._financial_facts()
    eligible = {"2023-12-31": [], "2024-12-31": []}
    later = {}
    visible = []
    for acc, cik, _, end, ready in docs:
        if ready > now or (scope != "all" and cik not in members):
            continue
        holds = sorted(t for t in amendments.get(acc, ()) if t <= now)
        visible.append((acc, ready, holds))
        when = str(end)
        if when not in eligible:
            continue
        ca = known.get((acc, "us-gaap:AssetsCurrent"))
        cl = known.get((acc, "us-gaap:LiabilitiesCurrent"))
        issue = "pending_correction" if holds else ("missing_balance" if None in (ca, cl) else None)
        if when == "2024-12-31":
            require(cik not in later, "Ambiguous issuer and year")
            later[cik] = (acc, issue)
        if issue is None:
            eligible[when].append([cik, acc, ca, cl, ca-cl])
    for group in eligible.values():
        group.sort(key=lambda row: (-row[4], row[0]))
    first = eligible["2023-12-31"][:k]
    ranked = eligible["2024-12-31"]
    positions = {row[0]: (i, row[4]) for i, row in enumerate(ranked, 1)}
    cutoff, threshold = (ranked[k-1][0], ranked[k-1][4]) if len(ranked) >= k else (None, None)
    second = []
    for i, (cik, acc, *_) in enumerate(first, 1):
        new_id, issue = later.get(cik, (None, "no_visible_filing"))
        rank, value = positions.get(cik, (None, None))
        require((issue is None) == (rank is not None), "Wrong issuer status")
        margin = value-threshold if None not in (value, threshold) else None
        status = issue or ("retained" if rank <= k else "below_cut")
        second.append([i, cik, acc, new_id, value, rank, len(ranked), cutoff, threshold, margin, status])
    signature = facts.sec.reference.signature
    portfolio = signature([OPENING, scope, members])
    stamp = signature([facts.FIN["source"], portfolio, sorted(visible)])
    return first, second, [f"filings-v2/{now.date()}/{stamp}"] * (1+bool(first))


def verify(goal, scope, params, at, tenant, receipt):
    """Verify the original continuation.workflows.execute return value for an authorized request."""
    try:
        require(type(at) is str and type(tenant) is str and type(scope) is str and type(params) is dict
                and type(params["k"]) is int and 0 < params["k"] < 2**31, "Invalid tracking request")
        now = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
        require(now.isoformat()+"Z" == at and OPENING <= now < END, "Incorrect UTC timestamp")
        domain, module = {wiki.TOOL: ("wiki", wiki), finance.TOOL: ("filings", finance)}[goal]
        require(_allowed(tenant, domain, now), "Unauthorized tracking request")
        first, second, snapshots = (_pages(scope, params, now, tenant) if domain == "wiki"
                                    else _filings(scope, params, now))
        require(type(receipt) is dict and "error" not in receipt and receipt.get("tenant", tenant) == tenant
                and receipt.get("at", at) == at, "Wrong request context")
        # Only the bilingual template comes from the service. Values, dates, scopes
        # and row order above have no dependency on the tool response.
        facts._fields(receipt, parent=module.PARENT, detail=goal, domain=domain, scope=scope,
                      text=module.text(goal, scope, params, at), first=first, second=second,
                      verified=True, sql_calls=len(snapshots), status="verified" if first else "empty_parent_skipped",
                      snapshot=snapshots[-1], step_snapshots=snapshots)
    except (KeyError, IndexError, OverflowError, TypeError) as exc:
        raise ValueError("Invalid tracking request or receipt") from exc
    return True
