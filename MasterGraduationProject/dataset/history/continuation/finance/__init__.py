"""Follow the same companies across two year-end working-capital rankings."""
from contextlib import closing
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from expanded.sec import OPENING, scoped_sql
from live.finance import PORTFOLIOS, EN_COMPANIES
from scale.finance import Backend as Frozen
from unified.sec import SCRIPTS, _bind, _check, _columns, _json_cell, reference

PARENT = "filings/working_capital"
TOOL = "filings/capital_retention"
TOOLS = (TOOL,)
PARENTS = {TOOL: PARENT}
PATH = Path(__file__).with_name("capital_retention.sql")
SQL = {TOOL: PATH.read_text(encoding="utf8")}
SCOPED = {TOOL: scoped_sql(SQL[TOOL])}
SQL_HASHES = {TOOL: sha256(SQL[TOOL].encode()).hexdigest()}
SCOPED_HASHES = {TOOL: sha256(SCOPED[TOOL].encode()).hexdigest()}
PARENT_COLUMNS = "cik accession current_assets current_liabilities working_capital".split()
COLUMNS = {TOOL: ("original_rank cik original_accession next_accession next_capital_usd next_rank "
                  "eligible_count cutoff_cik cutoff_usd margin_usd outcome").split()}
TYPES = {TOOL: "BIGINT VARCHAR VARCHAR VARCHAR HUGEINT BIGINT BIGINT VARCHAR HUGEINT HUGEINT VARCHAR".split()}
ORIGINAL = date(2023, 12, 31)
NEXT = date(2024, 12, 31)


def _args(params, at, tenant):
    _check(type(params) is dict and params.keys() == {"k", "report_day"}, "rank parameters")
    args = _bind("working_capital", params, at, tenant)
    _check(args["report_day"] == ORIGINAL, "only the 2023 and 2024 December year-ends are covered")
    _check(OPENING <= args["clock"] < datetime(2025, 3, 1), "outside February replay")
    return args


def text(tool, portfolio, params, at):
    _check(tool == TOOL and portfolio in PORTFOLIOS, "retention question")
    k = _args(params, at, "template")["k"]
    return dict(
        zh=f"截至 {at}，只看{PORTFOLIOS[portfolio]}。按 2023 年末营运资本列前 {k} 家，"
           "给出公司编号、申报号、流动资产、流动负债和差额。"
           f"再看原榜单上的公司，哪些仍在同一范围 2024 年末的前 {k} 名？"
           "两期均按流动资产减流动负债从高到低，同额按公司编号升序。"
           "保持原顺序，列出原名次、后期申报号、营运资本和名次。区分留榜、出榜、未见可读年报、待核更正和缺失金额。"
           f"列明后期可排名家数、第 {k} 名公司编号与金额，以及各家金额减门槛的美元差额。"
           "人数不足时门槛与差额留空，不能排名的公司仍保留。",
        en=f"As of {at}, consider {EN_COMPANIES[portfolio]}. Show the top {k} at December 2023 year-end, "
           "giving each CIK, filing accession, current assets, current liabilities and the difference. "
           f"Which of these companies remain in the top {k} of the same full group at December 2024 year-end? "
           "Rank by current assets less current liabilities, highest first, breaking ties by ascending CIK. "
           "Keep the old order and positions. Show the later accession, working capital and rank. Distinguish "
           "retention, falling below the cutoff, no visible filing, pending correction and missing balances. "
           f"Show the later eligible count, the CIK and amount at rank {k}, and each amount less that cutoff in USD. "
           "Leave the cutoff and gaps blank for a short list. Retain unrankable companies.")


def recompute(keys, k, clock, docs, amendments, known):
    """Rebuild the full comparison group from the independently audited balances."""
    later = {}
    for acc, cik, _, period, ready in docs:
        if period != NEXT or ready > clock:
            continue
        _check(cik not in later, "duplicate issuer and period")
        held = any(t <= clock for t in amendments.get(acc, ()))
        ca, cl = (known.get((acc, tag)) for tag in reference.TAGS[2:])
        if held:
            later[cik] = acc, None, "pending_correction"
        elif ca is None or cl is None:
            later[cik] = acc, None, "missing_balance"
        else:
            later[cik] = acc, ca-cl, None
    order = sorted((cik for cik, (_, n, _) in later.items() if n is not None),
                   key=lambda cik: (-later[cik][1], cik))
    ranks = {cik: i for i, cik in enumerate(order, 1)}
    cutoff = order[k-1] if len(order) >= k else None
    amount = later[cutoff][1] if cutoff else None
    result = []
    for i, (cik, acc) in enumerate(keys, 1):
        nxt, capital, reason = later.get(cik, (None, None, "no_visible_filing"))
        rank = ranks.get(cik)
        gap = capital-amount if capital is not None and amount is not None else None
        status = reason or ("retained" if rank <= k else "below_cut")
        result.append((i, cik, acc, nxt, capital, rank, len(order), cutoff, amount, gap, status))
    return result


class Backend(Frozen):
    def __init__(self, portable_dir=None):
        super().__init__(portable_dir or SCRIPTS / "portable_staging")
        self.queries.update(SQL)
        self.scoped.update(SCOPED)
        self.sql_hashes.update(SQL_HASHES)
        self.scoped_hashes.update(SCOPED_HASHES)

    def execute(self, tool, params, at, tenant, prior=None):
        if tool != TOOL:
            _check(prior is None, "unexpected prior")
            return super().execute(tool, params, at, tenant)
        _check(type(params) is dict, "financial slots")
        rest = params.copy()
        group = rest.pop("portfolio", "all")
        _check(type(group) is str and group in self.rosters, "portfolio")
        args = _args(rest, at, tenant)
        clock = args["clock"]
        allowed = any(t == tenant and s == "filings" and datetime.fromisoformat(lo) <= clock
                      < datetime.fromisoformat(hi) for t, s, lo, hi in self.rules)
        active = self.db.execute("""SELECT count(*) FROM policy WHERE tenant=? AND scope='filings'
                                    AND valid_from<=? AND ?<valid_until""", [tenant, clock, clock]).fetchone()[0] > 0
        if not active or not allowed:
            return dict(status="denied", verified=allowed == active, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if allowed == active else "policy_mismatch")
        members = list(self.rosters[group])
        extra = {} if group == "all" else {"members": members}
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if (group == "all" or r[1] in members) and r[4] <= clock]
        visible = sorted((a, ready, sorted(t for t in amendments.get(a, ()) if t <= clock))
                         for a, _, _, _, ready in selected)
        digest = reference.signature([OPENING, group, members])
        stamp = reference.signature([self.source_sha256, digest, visible])
        snapshot = f"filings-v2/{clock.date()}/{stamp}"
        expected_bindings = dict(tenant=tenant, clock=at, **rest)
        expected = reference.answers((selected, amendments, questions, known), args)["working_capital"]
        applied = self.sql_hashes if group == "all" else self.scoped_hashes
        _check(type(prior) is dict and prior.get("verified") is True and prior.get("tool", PARENT) == PARENT
               and prior.get("status") == ("ok" if expected else "empty") and prior.get("columns") == PARENT_COLUMNS
               and prior.get("sql_sha256") == self.sql_hashes[PARENT] and prior.get("scoped_sql_sha256") == applied[PARENT]
               and prior.get("bindings") == expected_bindings and prior.get("scope_bindings") == extra
               and prior.get("portfolio") == group and prior.get("portfolio_sha256") == digest
               and prior.get("snapshot") == snapshot and prior.get("rows") == [list(r) for r in expected]
               and prior.get("reference_sha256") == reference.signature(expected) == reference.signature(prior["rows"]),
               "wrong company list, tenant, time, values or order")
        keys = [r[:2] for r in prior["rows"]]
        bindings = dict(expected_bindings, reports=keys, next_day=str(NEXT))
        common = dict(portfolio=group, portfolio_sha256=digest, portfolio_size=len({r[1] for r in selected}),
                      scope_bindings=extra, snapshot=snapshot, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      bindings=bindings, sql_sha256=self.sql_hashes[TOOL], scoped_sql_sha256=applied[TOOL],
                      source_tool=PARENT, source_rows_sha256=prior["reference_sha256"])
        if not keys:
            return dict(**common, status="skipped", verified=True, reason="empty_rank", sql_calls=0,
                        sql_ms=0.0, rows=[], columns=[], null_cells=0, verification="empty_input")
        sql = self.queries[TOOL] if group == "all" else self.scoped[TOOL]
        _check(sha256(sql.encode()).hexdigest() == applied[TOOL], "statement drift")
        start = perf_counter_ns()
        cursor = self.db.execute(sql, dict(bindings, clock=clock, **extra))
        rows = cursor.fetchall()
        ms = (perf_counter_ns()-start)/1e6
        cols = _columns(cursor.description)
        evidence = recompute(keys, args["k"], clock, selected, amendments, known)
        valid = rows == evidence and cols == COLUMNS[TOOL] and [str(c[1]) for c in cursor.description] == TYPES[TOOL]
        out = dict(**common, status="ok" if valid else "unknown", verified=valid, columns=cols,
                   rows=[[_json_cell(v) for v in row] for row in rows], verification="ordered_filing_facts",
                   reference_sha256=reference.signature(evidence), sql_calls=1, sql_ms=ms,
                   null_cells=sum(v is None for row in rows for v in row))
        if not valid:
            out["error"] = "retention_contract_or_value_mismatch"
        return out


def run(portfolio, params, at, tenant):
    """No caller-supplied keys. Stop after denial or an empty first step."""
    _check(type(params) is dict and "portfolio" not in params, "scope is a trusted argument")
    _args(params, at, tenant)
    args = dict(params, portfolio=portfolio)
    with closing(Backend()) as engine:
        first = engine.execute(PARENT, args, at, tenant)
        _check(first["verified"], "rank verification failed")
        if first["status"] in ("denied", "empty"):
            return [first]
        second = engine.execute(TOOL, args, at, tenant, prior=first)
        _check(second["verified"], "retention verification failed")
        return [first, second]
