"""Validate current fiscal-year usability of inline monetary observations on the unchanged February V5 release.

Run from dataset/history with python -B -m briefing.filings. No network
access or files outside results/briefing_filings are needed for output.
"""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from statistics import median
from math import ceil
from datetime import date, datetime
from functools import lru_cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter_ns

# Resolve the active interpreter's lxml before the historical audit prepends
# its Python 3.12 dependency directory.
try:
    from lxml import etree
except ModuleNotFoundError:
    # The project's Python 3.12 runtime ships lxml in the audit dependencies.
    from business.filings.source_audit import etree

from continuity.reports import Backend as Previous, FROZEN, MANIFEST_SHA256, SUMMARY_SHA256, _bytes
from expanded.sec import OPENING, scoped_sql
from live.finance import PORTFOLIOS, EN_COMPANIES
from unified.sec import RESULTS, SCRIPTS, _bind, _check, _checked, _columns, _json_cell, reference
from business.filings import source_audit as xml
from continuity import finance_sources as indexes, finance_facts as originals
from unified.sec import duckdb

HERE = Path(__file__).resolve().parent
OUTPUT = RESULTS / "briefing_filings"
USABILITY = "filings/fact_usability"
TOOLS = (USABILITY,)
PARENTS = {USABILITY: "filings/latest_report"}
PARENT_COLUMNS = {USABILITY: "cik symbol period accession ready held".split()}
KEYS = {USABILITY: "reports"}
STATES = "usable other_period_only no_current_usd dimensional_only unreadable conflict precision_mismatch".split()
COUNTS = ["observations", "item_count", *STATES, "mixed_period", "mixed_scope", "mixed_unit", "agreeing_repeats"]
COLUMNS = {USABILITY: "list_position cik accession evidence".split() + COUNTS + ["review"]}
TYPES = {USABILITY: "BIGINT VARCHAR VARCHAR VARCHAR".split() + ["BIGINT"] * len(COUNTS) + ["VARCHAR"]}
PATHS = {t: HERE / "sql" / ("filings_" + t.split("/")[1] + ".sql") for t in TOOLS}
SQL = {t: p.read_text(encoding="utf8") for t, p in PATHS.items()}
SCOPED = {t: scoped_sql(q) for t, q in SQL.items()}
SQL_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SQL.items()}
SCOPED_HASHES = {t: sha256(q.encode()).hexdigest() for t, q in SCOPED.items()}


def _decimal(el):
    """Exact integral dollars. Unsupported transformations yield an unknown observation."""
    if len(el) or el.get(xml.XSI, "false") not in ("false", "0") or el.get("continuedAt"):
        return None
    fmt, scale = el.get("format"), el.get("scale", "0")
    if fmt and not el.nsmap.get("ixt", "").startswith("http://www.xbrl.org/inlineXBRL/transformation/"):
        return None
    if not re.fullmatch(r"[+-]?\d{1,2}", scale) or el.get("sign") not in (None, "-"):
        return None
    if fmt == "ixt:fixed-zero":
        return 0
    raw = (el.text or "").strip()
    if fmt not in (None, "ixt:num-dot-decimal", "ixt:numdotdecimal") or ("," in raw and not fmt):
        return None
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", raw):
        return None
    with localcontext() as ctx:
        ctx.prec = max(64, len(raw)+2)
        num = Decimal(raw.replace(",", "")).scaleb(int(scale))
        if num != num.to_integral_value() or abs(num) >= 10**36:
            return None
        return int(-num if el.get("sign") else num)


def _unit_code(unit):
    """Resolve qualified names and order-independent measure products, including currency/share."""
    def factors(group):
        measures = group.findall("x:measure", xml.NS)
        _check(len(group) == len(measures) > 0, "unknown unit content")
        result = []
        for measure in measures:
            key = measure.text.strip()
            prefix, local = key.split(":", 1) if ":" in key else (None, key)
            uri = measure.nsmap[prefix]
            result.append((uri, local))
        return sorted(result)
    divide = unit.find("x:divide", xml.NS)
    if divide is None:
        top, bottom = factors(unit), []
    else:
        _check(len(unit)==1 and len(divide)==2, "unexpected ratio")
        top = factors(divide.find("x:unitNumerator", xml.NS))
        bottom = factors(divide.find("x:unitDenominator", xml.NS))
    if not bottom and top == [("http://www.xbrl.org/2003/iso4217", "USD")]:
        return "USD"
    return json.dumps([top, bottom], separators=(",", ":"))


def _parse(blob, metadata, inventory):
    """Align each raw XML element to its signed projection by document ordinal."""
    root = etree.fromstring(blob, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                                  recover=False, remove_comments=False))
    def field(name):
        nodes = root.xpath("//i:nonNumeric[@name=$name]", name="dei:"+name, namespaces=xml.NS)
        found = {(" ".join("".join(n.itertext()).split()), n.get("contextRef")) for n in nodes}
        _check(len(found)==1, "ambiguous DEI field")
        return found.pop()
    owner, _ = field("EntityCentralIndexKey")
    form, _ = field("DocumentType")
    _, report_ctx = field("DocumentPeriodEndDate")
    _check(owner.zfill(10)==metadata["cik"] and form=="10-K", "issuer or form")
    contexts, units = {}, {}
    for ctx in root.xpath("//x:context", namespaces=xml.NS):
        key = ctx.get("id")
        entity = ctx.find("x:entity/x:identifier", xml.NS)
        _check(key and key not in contexts and entity.get("scheme")=="http://www.sec.gov/CIK", "context owner")
        period = ctx.find("x:period", xml.NS)
        instant = period.findtext("x:instant", namespaces=xml.NS)
        lo = date.fromisoformat(instant or period.findtext("x:startDate", namespaces=xml.NS))
        hi = date.fromisoformat(instant or period.findtext("x:endDate", namespaces=xml.NS))
        dim = ctx.find("x:entity/x:segment", xml.NS) is not None or ctx.find("x:scenario", xml.NS) is not None
        _check(dim or (len(ctx)==2 and len(ctx.find("x:entity", xml.NS))==1), "unexpected plain context")
        contexts[key] = (lo, hi, "instant" if instant else "duration", dim, entity.text.strip().zfill(10))
    for unit in root.xpath("//x:unit", namespaces=xml.NS):
        key = unit.get("id")
        _check(key and key not in units, "unit id")
        units[key] = _unit_code(unit)
    start, end, kind, dim, cik = contexts[report_ctx]
    _check(str(end)==metadata["period"] and cik==metadata["cik"] and not dim and kind=="duration" and start<end,
           "fiscal year end")
    for ordinal, el in enumerate(root.iter()):
        if el.tag != "{"+xml.NS["i"]+"}nonFraction":
            continue
        inventory["inline_numeric"] += 1
        ctx, tag = el.get("contextRef"), el.get("name")
        lo, hi, kind, dim, issuer = contexts[ctx]
        unit = units[el.get("unitRef")]
        prefix = tag.split(":", 1)[0]
        uri = el.nsmap.get(prefix, "")
        if not re.fullmatch(r"https?://fasb\.org/us-gaap/[0-9]{4}", uri):
            inventory["outside_us_gaap"] += 1
            continue
        _check(prefix=="us-gaap", "non-canonical taxonomy label")
        if issuer != cik:
            inventory["other_issuer"] += 1
            continue
        inventory["standard"] += 1
        inventory["dimensional"] += dim
        inventory["usd"] += unit=="USD"
        precision = el.get("decimals", "")
        label = ("INF" if precision=="INF" else str(int(precision))
                 if re.fullmatch(r"[+-]?[0-9]{1,3}", precision) else None)
        value = None
        if unit=="USD" and not dim:
            value = _decimal(el)
            exact = xml.amount(el)
            if exact is not None and abs(exact)>=10**36:
                exact = None
            _check(value==exact, "decimal and rational values disagree")
        yield (ordinal, tag, kind, lo, hi, dim, ctx, unit, value, label, start, end)


@lru_cache(maxsize=1)
def evidence():
    filings, annual, _ = indexes.load_sources()
    _check(len(filings)==40, "annual report set")
    facts, grouped = [], defaultdict(lambda: defaultdict(list))
    inventory = Counter()
    for acc, row in sorted(filings.items()):
        stamp = dict(sha256=row["sha256"], size=int(row["bytes"]))
        blob = originals.source_bytes(acc, stamp)
        for ordinal, tag, kind, lo, hi, dim, ctx, unit, value, label, start, end in _parse(blob, annual[acc], inventory):
            facts.append((acc, ordinal, tag, kind, lo, hi, dim, ctx, unit, value, label, start))
            active = hi==end and lo==(end if kind=="instant" else start)
            grouped[acc][tag,kind].append((active, dim, unit, ordinal, ctx, value, label))
    _check(inventory["inline_numeric"]==79668, "incomplete original coverage")
    metadata = dict(files=len(filings), observations=dict(inventory), distinct_us_gaap_tags=len({row[2] for row in facts}),
                    document_hashes={a:r["sha256"] for a,r in filings.items()},
                    observation_sha256=reference.signature(facts))
    return facts, grouped, metadata


def install(db, facts):
    db.execute("""CREATE TEMP TABLE checked_facts(
                  acc VARCHAR,ordinal INTEGER,tag VARCHAR,span VARCHAR,lo DATE,hi DATE,dim BOOLEAN,ctx VARCHAR,
                  unit_code VARCHAR,usd HUGEINT,precision_label VARCHAR,year_start DATE)""")
    sql = "INSERT INTO checked_facts SELECT " + ",".join("unnest(?)" for _ in range(12))
    for offset in range(0, len(facts), 2048):
        db.execute(sql, [list(column) for column in zip(*facts[offset:offset+2048], strict=True)])
    matched = db.execute("""
        SELECT count(*) FROM checked_facts c JOIN fact f
        ON c.acc=f.accession AND c.ordinal=f.ordinal AND c.tag=f.tag AND c.span=f.span
           AND c.lo=f.start_day AND c.hi=f.end_day AND c.dim=f.has_dimensions AND c.ctx=f.context_ref
           AND (c.unit_code='USD')=coalesce(f.unit='iso4217:USD',false)
    """).fetchone()[0]
    _check(matched==len(facts), "signed and raw fact coordinates disagree")


def _keys(tool, rows):
    _check(tool==USABILITY, "tool")
    return [[row[0], row[3]] for row in rows]


def classify(rows):
    active = [x for x in rows if x[0]]
    dollars = [x for x in active if x[2]=="USD"]
    selected = [x for x in dollars if not x[1]]
    if not active:
        return "other_period_only", selected
    if not dollars:
        return "no_current_usd", selected
    if not selected:
        return "dimensional_only", selected
    amounts = {x[5] for x in selected}
    precision = {x[6] for x in selected}
    if None in amounts:
        return "unreadable", selected
    if len(amounts)>1:
        return "conflict", selected
    if None in precision or len(precision)>1:
        return "precision_mismatch", selected
    return "usable", selected


def recompute(keys, current, grouped):
    result = []
    for pos, (cik, acc) in enumerate(keys, 1):
        _check(current[acc][0]==cik, "issuer")
        groups = grouped.get(acc)
        if current[acc][1] or not groups:
            state = "pending_correction" if current[acc][1] else "no_standard_facts"
            result.append((pos,cik,acc,state,*([None]*(len(COUNTS)+1))))
            continue
        counts, review = Counter(), []
        for (tag, kind), records in sorted(groups.items()):
            state, selected = classify(records)
            counts["observations"] += len(records)
            counts["item_count"] += 1
            counts[state] += 1
            counts["mixed_period"] += len({x[0] for x in records})>1
            counts["mixed_scope"] += len({x[1] for x in records})>1
            counts["mixed_unit"] += len({x[2] for x in records})>1
            counts["agreeing_repeats"] += state=="usable" and len(selected)>1
            if state in ("unreadable","conflict","precision_mismatch"):
                for _, _, _, ordinal, ctx, usd, label in selected:
                    review.append(dict(tag=tag, period_kind=kind, reason=state, ordinal=ordinal,
                                       context_ref=ctx, usd=usd, decimals=label))
        result.append((pos,cik,acc,"available",*[counts[k] for k in COUNTS],
                       json.dumps(review, separators=(",", ":"), ensure_ascii=False)))
    return result


class Backend(Previous):
    def __init__(self, portable_dir=None):
        # The signed projection avoids loading source_xml BLOBs into DuckDB.
        super().__init__(portable_dir or SCRIPTS / "portable_staging")
        try:
            self.queries.update(SQL)
            self.scoped.update(SCOPED)
            self.sql_hashes.update(SQL_HASHES)
            self.scoped_hashes.update(SCOPED_HASHES)
            facts, self.grouped, self.receipt = evidence()
            install(self.db, facts)
            self.source_hashes["briefing_facts"] = self.receipt["observation_sha256"]
            self.source_hashes["briefing_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))
        except BaseException:
            self.close()
            raise

    def execute(self, tool, params, at, tenant, prior=None):
        if tool not in TOOLS:
            return super().execute(tool, params, at, tenant, prior)
        _check(type(params) is dict, "follow-up parameters")
        params = params.copy()
        group = params.pop("portfolio", "all")
        _check(type(group) is str and group in self.rosters, "portfolio")
        parent = PARENTS[tool]
        name = parent.split("/")[-1]
        args = _bind(name, params, at, tenant)
        clock = args["clock"]
        allowed = any(t == tenant and scope == "filings" and datetime.fromisoformat(lo) <= clock
                      < datetime.fromisoformat(hi) for t, scope, lo, hi in self.rules)
        active = self.db.execute("""SELECT count(*) FROM policy WHERE tenant=? AND scope='filings'
                                    AND valid_from<=? AND ?<valid_until""", [tenant, clock, clock]).fetchone()[0] > 0
        if not active or not allowed:
            return dict(status="denied", verified=allowed == active, columns=[], rows=[], sql_ms=0.0,
                        snapshot="", sql_calls=0, verification="tenant_policy",
                        reason="no_active_filing_scope" if allowed == active else "policy_mismatch")
        _check(clock >= OPENING, "before roster freeze")
        members = list(self.rosters[group])
        extra = {} if group == "all" else {"members": members}
        docs, amendments, questions, known = self.data
        selected = [r for r in docs if (group == "all" or r[1] in members) and r[4] <= clock]
        visible = sorted((a, ready, sorted(t for t in amendments[a] if t <= clock))
                         for a, _, _, _, ready in selected)
        digest = reference.signature([OPENING, group, members])
        stamp = reference.signature([self.source_sha256, digest, visible])
        snapshot = f"filings-v2/{clock.date()}/{stamp}"
        expected_bindings = dict(tenant=tenant, clock=at)
        parent_rows = reference.answers((selected, amendments, questions, known), args)[name]
        wire_rows = [[_json_cell(x) for x in row] for row in parent_rows]
        applied = self.sql_hashes if group == "all" else self.scoped_hashes
        _check(type(prior) is dict and prior.get("verified") is True and
               prior.get("status") == ("ok" if parent_rows else "empty") and
               prior.get("tool", parent) == parent and prior.get("columns") == PARENT_COLUMNS[tool] and
               prior.get("sql_sha256") == self.sql_hashes[parent] and prior.get("scoped_sql_sha256") == applied[parent]
               and prior.get("bindings") == expected_bindings and prior.get("portfolio") == group
               and prior.get("portfolio_sha256") == digest and prior.get("scope_bindings") == extra
               and prior.get("snapshot") == snapshot and prior.get("reference_sha256") == reference.signature(parent_rows)
               and prior.get("rows") == wire_rows and reference.signature(prior["rows"]) == reference.signature(wire_rows),
               "incorrect or stale parent receipt")
        keys = _keys(tool, prior["rows"])
        bindings = {"clock": clock, "tenant": tenant, KEYS[tool]: keys}
        sql = self.queries[tool] if group == "all" else self.scoped[tool]
        _check(sha256(sql.encode()).hexdigest() == applied[tool], "SQL drift")
        common = dict(portfolio=group, portfolio_sha256=digest, portfolio_size=len({r[1] for r in selected}),
                      scope_bindings=extra, snapshot=snapshot, visible_reports=len(visible),
                      pending_corrections=sum(bool(row[2]) for row in visible),
                      bindings=dict(bindings, clock=at), sql_sha256=self.sql_hashes[tool],
                      scoped_sql_sha256=applied[tool], source_tool=parent,
                      source_rows_sha256=prior["reference_sha256"], evidence_sha256=self.receipt["observation_sha256"])
        if not keys:
            return dict(**common, status="skipped", verified=True, reason="no_selected_keys",
                        sql_calls=0, sql_ms=0.0, rows=[], columns=[], null_cells=0, verification="empty_input")
        start = perf_counter_ns()
        cursor = self.db.execute(sql, dict(bindings, **extra))
        rows = cursor.fetchall()
        elapsed = (perf_counter_ns()-start)/1e6
        columns = _columns(cursor.description)
        current = {row[3]: (row[0], row[-1]) for row in parent_rows}
        expected = recompute(keys, current, self.grouped)
        valid = (columns == COLUMNS[tool] and [str(c[1]) for c in cursor.description] == TYPES[tool]
                 and rows == expected and len(rows) == len(keys))
        out = dict(**common, status="ok" if valid else "unknown", verified=valid, columns=columns,
                   rows=[[_json_cell(x) for x in row] for row in rows], verification="ordered_filing_facts",
                   reference_sha256=reference.signature(expected), sql_calls=1, sql_ms=elapsed,
                   null_cells=sum(x is None for row in rows for x in row))
        if not valid:
            out["error"] = "filing_detail_contract_or_value_mismatch"
        return out


TEXT = {
    USABILITY: (
        "按公司编号列出最新可读的年报、股票代码、期末、申报号、可读时间和更正状态。再按原序检查每份原件的当期美元取数质量。"
        "分别按美国会计准则标签与时点或期间分组，只接受当期期末或完整财年无维度的合并美元金额。"
        "统计记录、分组和可用项数，区分仅有其他期间、当期无美元、当期美元均有维度、金额不可读、数值冲突及精度不明或不一致的分组。"
        "另计兼有当期与其他期间、兼有带维度与不带维度的记录、存在多种单位、重复但可用的分组数。针对金额不可读、冲突及精度问题，列出标签、期间类型、原因、原文位置、上下文、金额和精度。已有更正时暂停取数。",
        "List the latest available 10-K per issuer in CIK order with symbol, period end, accession, availability and "
        "amendment status. In that order check current-year USD extraction quality by US GAAP tag and period type. "
        "Use only dimensionless consolidated dollar facts at year-end or over the exact full fiscal year. "
        "Count observations, groups, usable groups, prior or other dates only, no current USD, dimensional USD only, "
        "unreadable amounts, conflicting amounts and missing or inconsistent decimals. Separately count groups "
        "spanning current and other dates, mixed dimension coverage, multiple units, and usable repetitions. "
        "For unreadable amounts, conflicts and precision issues list the tag, period type, reason, XML ordinal, "
        "context, USD and decimals. Suspend extraction for amended filings."),
}


def text(tool, portfolio, params, at):
    _check(not params, "no public analysis slots")
    zh, en = TEXT[tool]
    return dict(zh=f"截至 {at}，请在{PORTFOLIOS[portfolio]}范围内分析。" + zh,
                en=f"As of {at}, consider {EN_COMPANIES[portfolio]}. " + en)


def timing(values):
    if not values:
        return dict(executions=0)
    ordered = sorted(values)
    return dict(executions=len(values), total_ms=sum(values), mean_ms=sum(values)/len(values),
                min_ms=ordered[0], p50_ms=median(values), p95_ms=ordered[ceil(.95*len(values))-1],
                p99_ms=ordered[ceil(.99*len(values))-1], max_ms=ordered[-1])


def reachability(distinct_rows):
    states, counts, affected = Counter(), Counter(), Counter()
    records = []
    for row in sorted(distinct_rows.values(), key=lambda r: (r[1],r[2])):
        states[row[3]] += 1
        item = dict(zip(COLUMNS[USABILITY], row, strict=True))
        item.pop("list_position")
        if item["evidence"] == "available":
            item["review"] = json.loads(row[-1])
            counts.update({key:item[key] for key in COUNTS})
            affected.update({key:int(item[key]>0) for key in COUNTS})
            _check(item["item_count"]==sum(item[k] for k in STATES), "incomplete classification")
        records.append(item)
    return dict(distinct_observed_reports=len({i["accession"] for i in records}), observed_states=len(records),
                states=states, distinct_report_totals=counts, reports_with_items=affected, reports=records)


def audit(recompute_parent=True):
    """Every matching single-step source, including empty and unauthorized cases."""
    original = json.loads(_checked(FROZEN / "manifest.json", MANIFEST_SHA256))
    summary = json.loads(_checked(FROZEN / "dual/summary.json", SUMMARY_SHA256))
    _check(summary["manifest_sha256"] == MANIFEST_SHA256, "original execution release")
    def lines(name, checksum):
        path = FROZEN / name
        with path.open("rb") as src:
            h = sha256()
            while chunk := src.read(1024 * 1024):
                h.update(chunk)
            _check(h.hexdigest() == checksum, "source digest " + name)
        with gzip.open(path, "rb") as f:
            yield from f
    source = [lines(k, original["files"][k]) for k in ("requests.jsonl.gz", "bindings.jsonl.gz")]
    source.append(lines("dual/trace.jsonl.gz", summary["trace_sha256"]))
    by_parent = {parent: child for child, parent in PARENTS.items()}
    stats = {t: Counter(requests=0, parent_sql=0, parent_empty=0, denied=0, no_key=0,
                        verified_sql=0, returned_rows=0, selected_keys=0, mismatches=0) for t in TOOLS}
    evidence, days, scopes, tenants = sha256(), set(), set(), set()
    checks, examples = [], {}
    actions = {t: Counter() for t in TOOLS}
    unique = {t: set() for t in TOOLS}
    started = perf_counter_ns()
    engine = Backend()
    setup_ms = (perf_counter_ns() - started)/1e6
    distinct_rows, parent_ms, child_ms = {}, [], []
    try:
        outcomes = {t: Counter() for t in TOOLS}
        for n, (rq, binding, trace) in enumerate(zip(*source, strict=True), 1):
            context = json.loads(binding)
            parent = context["intent"]
            if parent not in by_parent:
                continue
            req, original_step = json.loads(rq), json.loads(trace)
            _check(req["id"] == context["id"] == original_step["id"] and req["at"].startswith("2025-02-")
                   and original_step["at"] == req["at"], "request alignment")
            _check(context["steps"] == [parent] and context["deliverable"] == "single"
                   and len(original_step["steps"]) == 1, "source step")
            t = by_parent[parent]
            s = stats[t]
            actions[t][context["action"]] += 1
            params = dict(context["params"], portfolio=context["object"])
            at, tenant = req["at"], req["tenant"]
            first = original_step["steps"][0]
            _check(first["host"] == "gpu05" and first["tool"] == parent, "source filing step")
            if recompute_parent:
                fresh = engine.execute(parent, params, at, tenant)
                _check(all(first[k] == value for k, value in fresh.items() if k != "sql_ms"),
                       "historical parent differs " + req["id"])
                if fresh["sql_calls"]:
                    parent_ms.append(fresh["sql_ms"])
            second = engine.execute(t, params, at, tenant, first)
            _check(first["verified"] and second["verified"], "failed recheck " + req["id"])
            s["requests"] += 1
            s["parent_sql"] += first["sql_calls"]
            s["parent_empty"] += first["status"] == "empty"
            s["parent_rows"] += len(first["rows"])
            s["denied"] += second["status"] == "denied"
            s["no_key"] += second["status"] == "skipped"
            s["verified_sql"] += second["sql_calls"]
            s["returned_rows"] += len(second["rows"])
            s["selected_keys"] += len(second.get("bindings", {}).get(KEYS[t], ()))
            if second["sql_calls"]:
                unique[t].add(second["reference_sha256"])
                child_ms.append(second["sql_ms"])
                for row in second["rows"]:
                    outcomes[t][row[3]] += 1
                    pair = tuple(row[1:4])
                    previous = distinct_rows.setdefault(pair, row)
                    _check(previous[1:] == row[1:], "facts changed for the same verified pair")
                if t not in examples:
                    examples[t] = dict(v5_row=n, id=req["id"], portfolio=params["portfolio"], at=at,
                                       proposed_text=text(t, params["portfolio"], context["params"], at),
                                       first_rows=first["rows"], next_rows=second["rows"])
            _check(first["snapshot"] == second["snapshot"] and
                   (first["status"] == "denied") == (second["status"] == "denied"), "snapshot or policy")
            line = [req["id"], tenant, at, params, parent, first["status"], first.get("reference_sha256"),
                    t, second["status"], second.get("bindings"), second.get("reference_sha256"), second["snapshot"]]
            evidence.update((json.dumps(line, sort_keys=True, separators=(",", ":"))+"\n").encode())
            checks.append(dict(v5_row=n, id=req["id"], action=context["action"], parent=parent, detail=t, status=second["status"],
                               parent_sha256=first.get("reference_sha256"), rows=len(second["rows"]),
                               parent_sql_ms=fresh["sql_ms"] if recompute_parent and fresh["sql_calls"] else None,
                               detail_sql_ms=second["sql_ms"] if second["sql_calls"] else None,
                               accessible_reports=sum(r[3]=="available" for r in second["rows"]),
                               usable_items=sum(r[6] or 0 for r in second["rows"]),
                               review_items=sum(sum(x or 0 for x in r[10:13]) for r in second["rows"]),
                               detail_sha256=second.get("reference_sha256"), verified=second["verified"]))
            days.add(at[:10])
            scopes.add(params["portfolio"])
            tenants.add(tenant)
            if sum(r["requests"] for r in stats.values()) % 1000 == 0:
                print("validated", sum(r["requests"] for r in stats.values()), flush=True)
        _check(n == original["count"] == summary["requests"] and len(days) == 28 and
               len({r["id"] for r in checks}) == len(checks) == 2089, "partial February projection")
        for t, s in stats.items():
            _check(s["requests"] == s["denied"]+s["no_key"]+s["verified_sql"], t)
            s["distinct_nonempty_ordered_results"] = len(unique[t])
        return dict(requests_generated=False, request_stream_modified=False, original_requests_scanned=n,
                    matched_parent_requests=sum(s["requests"] for s in stats.values()),
                    source_month="2025-02", covered_days=len(days), portfolios=len(scopes), tenants=sorted(tenants),
                    mode="local follow-up validation on existing single-step contexts, not observed user demand",
                    examples=examples, example_rule="first nonempty follow-up in frozen order",
                    facts=engine.receipt, row_outcomes=outcomes, reachability=reachability(distinct_rows),
                    sql_timing=dict(local_parent=timing(parent_ms), local_detail=timing(child_ms), setup_ms=setup_ms,
                                    duckdb=duckdb.__version__, threads=1,
                                    boundary="Local execute through fetchall. No time for policy, verification, "
                                             "output encoding or XML loading. Detail SQL builds the exception list.",
                                    setup="Includes XML decoding, in-memory row loading and source checks."),
                    actions=actions, cache_measured=False, parent_reexecuted=recompute_parent,
                    results=stats, ordered_check_sha256=evidence.hexdigest(), source_hashes=engine.source_hashes,
                    parent_sql_hashes={t: engine.sql_hashes[t] for t in by_parent}), checks
    finally:
        engine.close()


def contracts():
    tool = USABILITY
    fields = [dict(name=n, type=ty) for n, ty in zip(COLUMNS[tool], TYPES[tool], strict=True)]
    entry = dict(parent=PARENTS[tool], parent_columns=PARENT_COLUMNS[tool],
                 public_inputs=dict(portfolio="opening portfolio name, default all",
                                    at="UTC YYYY-MM-DDTHH:MM:SSZ", tenant="authorized filing tenant at arrival"),
                 derived_input={"reports": "VARCHAR[][]"}, selector="Entire ordered list of (CIK, accession) pairs",
                 outputs=fields, text=dict(zip(("zh", "en"), TEXT[tool])),
                 sql_path=PATHS[tool].relative_to(HERE.parent).as_posix(),
                 sql_sha256=SQL_HASHES[tool], scoped_sql_sha256=SCOPED_HASHES[tool])
    return dict(tools={tool:entry}, order="One row per original parent in one-based list order.",
                policy="Validate tenant, clock, portfolio, exact snapshot and complete parent. Reject caller keys.",
                coverage="Only signed primary 10-K files in local custody. No exhibits or external sources.",
                empty="No parent rows skips SQL. Inactive tenants return no rows and no business SQL.",
                dates="Use the document period DEI context for fiscal-year start and end. Compare dates exactly. "
                      "Disclose pending amendments and suppress results without reverting to another document.",
                facts="All inline nonFraction US GAAP records with matching issuer. Group across the entire report "
                      "by local label and period type. Resolve unit ratios and products by expanded measure names. "
                      "For current consolidated dollars require exact USD measure and neither segment nor scenario.",
                partition="Exclusive in order: other dates only, no USD at the exact date, only dimensional USD, "
                          "unreadable or non-integral USD, conflicting stated values, unknown or mixed precision, "
                          "otherwise usable. Repeated values must agree in integer dollars and reported decimals.",
                review="Each original current plain USD observation for the unreadable, conflict and precision groups. "
                       "Ordinal is zero-based document-order root.iter() position including comments. Context references "
                       "and decimals are as disclosed, with unsupported or unavailable values represented by null.",
                overlap="Mixed period means current and other dates both occur. Mixed scope means dimensional "
                        "and dimensionless facts both occur. Multiple units use distinct normalized unit codes. "
                        "All three flags inspect the entire tag/period-type group and may overlap any partition. "
                        "Agreeing repeats count usable items with more than one qualifying observation.",
                limits="This is a conservative extraction rule. Mixed contexts and units are normal disclosures. "
                       "Different stated amounts may reflect rounding and do not imply misstatement.",
                templates="Use briefing.filings.text(child,portfolio,{},at) for portfolio and UTC clock.")


def main():
    if (OUTPUT / "manifest.json").exists():
        pins = json.loads((OUTPUT / "manifest.json").read_bytes())
        for name, digest in pins["inputs"].items():
            _checked(HERE.parent / name, digest)
        for name, digest in pins["files"].items():
            _checked(OUTPUT / name, digest)
        print("Verified existing immutable timing receipt.")
        return
    report, checks = audit()
    payload = {"audit.json": _bytes(report), "contracts.json": _bytes(contracts()),
               "checks.jsonl.gz": gzip.compress(b"".join(map(_bytes, checks)), mtime=0)}
    files = {name: sha256(blob).hexdigest() for name, blob in payload.items()}
    inputs = {"results/scale_feb_v5/manifest.json": MANIFEST_SHA256,
              "results/scale_feb_v5/dual/summary.json": SUMMARY_SHA256}
    for path in [Path(__file__), Path(xml.__file__), Path(indexes.__file__), Path(originals.__file__),
                 RESULTS / "finance_portable_v1.json", *PATHS.values()]:
        inputs[path.relative_to(HERE.parent).as_posix()] = sha256(path.read_bytes()).hexdigest()
    payload["manifest.json"] = _bytes(dict(files=files, inputs=inputs))
    OUTPUT.mkdir(exist_ok=True)
    for name, data in payload.items():
        dst = OUTPUT / name
        if not dst.exists():
            with dst.open("xb") as out:
                out.write(data)
        _check(dst.read_bytes() == data, "existing receipt differs " + name)
    print(json.dumps(report["results"]), report["ordered_check_sha256"], flush=True)


if __name__ == "__main__":
    main()
