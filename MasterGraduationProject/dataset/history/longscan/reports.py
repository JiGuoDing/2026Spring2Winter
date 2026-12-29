"""Validate annual comparative values on the unchanged February V5 release.

Run from dataset/history with python -B -m longscan.reports. No network
access or files outside results/longscan_reports are needed for output.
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
OUTPUT = RESULTS / "longscan_reports"
COMPARATIVE = "filings/comparative_facts"
TOOLS = (COMPARATIVE,)
PARENTS = {COMPARATIVE: "filings/latest_report"}
PARENT_COLUMNS = {COMPARATIVE: "cik symbol period accession ready held".split()}
KEYS = {COMPARATIVE: "reports"}
COUNTS = ("item_count comparable changed original_only comparative_only unreadable conflict "
          "precision_mismatch different_edition").split()
COLUMNS = {COMPARATIVE: ("list_position cik accession prior_accession prior_period prior_file_available "
                         "current_held prior_held evidence").split() + COUNTS + ["differences"]}
TYPES = {COMPARATIVE: "BIGINT VARCHAR VARCHAR VARCHAR DATE BOOLEAN BOOLEAN BOOLEAN VARCHAR".split()
                      + ["BIGINT"] * len(COUNTS) + ["VARCHAR"]}
HISTORY_RECEIPT = "9cf32b69360194d6e341285fe0ab89408602792cd8d14e839f77d2832d117c8f"
PATHS = {t: HERE / "sql" / ("reports_" + t.split("/")[1] + ".sql") for t in TOOLS}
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


def _read_document(blob, source, counts):
    """Read every monetary observation, not a hand-picked tag set. Do not carry XML trees forward."""
    doc = etree.fromstring(blob, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True,
                                                  recover=False, remove_comments=True))
    def field(name):
        nodes = doc.xpath("//i:nonNumeric[@name=$key]", key="dei:"+name, namespaces=xml.NS)
        choices = {(" ".join("".join(n.itertext()).split()), n.get("contextRef")) for n in nodes}
        _check(len(choices)==1, "ambiguous document identity")
        return choices.pop()
    cik, _ = field("EntityCentralIndexKey")
    form, _ = field("DocumentType")
    _, period_id = field("DocumentPeriodEndDate")
    _check(cik.zfill(10)==source["cik"] and form=="10-K", "issuer or form")
    contexts = {}
    for context in doc.xpath("//x:context[count(*)=2 and count(x:entity/*)=1 and "
                             "count(x:entity/x:identifier[@scheme='http://www.sec.gov/CIK'])=1]", namespaces=xml.NS):
        owner = context.xpath("normalize-space(x:entity/x:identifier)", namespaces=xml.NS)
        if owner.zfill(10) != source["cik"]:
            continue
        period = context.find("x:period", xml.NS)
        if period is None:
            continue
        start = period.findtext("x:startDate", namespaces=xml.NS)
        end = period.findtext("x:endDate", namespaces=xml.NS)
        instant = period.findtext("x:instant", namespaces=xml.NS)
        if instant and len(period) == 1:
            start = end = instant
        elif not (start and end and len(period)==2):
            continue
        key = context.get("id")
        _check(key and key not in contexts, "duplicate context")
        contexts[key] = ("instant" if instant else "duration", date.fromisoformat(start), date.fromisoformat(end))
    kind, start, end = contexts[period_id]
    _check(kind == "duration" and str(end) == source["period"] and start < end, "document fiscal period")
    units = {u.get("id") for u in xml.USD(doc)
             if u.get("id") and u[0].nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217"}
    rows = []
    for el in doc.iter("{"+xml.NS["i"]+"}nonFraction"):
        counts["inline_numeric"] += 1
        ctx, tag = el.get("contextRef"), el.get("name", "")
        if ctx not in contexts or el.get("unitRef") not in units:
            continue
        counts["consolidated_usd"] += 1
        year = re.fullmatch(r"https?://fasb\.org/us-gaap/([0-9]{4})", el.nsmap.get("us-gaap", ""))
        if not year or not tag.startswith("us-gaap:"):
            continue
        counts["standard_us_gaap_usd"] += 1
        precision = el.get("decimals", "")
        precision = ("INF" if precision == "INF" else str(int(precision))
                     if re.fullmatch(r"[+-]?[0-9]{1,3}", precision) else None)
        value = _decimal(el)
        independent_value = xml.amount(el)
        if independent_value is not None and abs(independent_value)>=10**36:
            independent_value = None
        _check(value == independent_value, "independent decimal and rational values disagree")
        counts["integer_usd"] += value is not None
        rows.append((*contexts[ctx], tag, int(year[1]), value, precision))
    return start, rows


@lru_cache(maxsize=1)
def evidence():
    """Read the pinned SEC index, all 40 original annual reports and 15 signed earlier originals."""
    receipt = json.loads(_checked(indexes.OUT / "summary.json", HISTORY_RECEIPT))
    for path in (Path(indexes.__file__), Path(originals.__file__)):
        _checked(path, receipt["code"][path.relative_to(HERE.parent).as_posix()])
    filings, annual, changes = indexes.load_sources()
    added = {}
    for filename, digest in receipt["files"].items():
        if filename.startswith("originals/") and filename.endswith(".json"):
            _checked(indexes.OUT / filename, digest)
            acc = Path(filename).stem
            added[acc] = annual[acc]
    _check(len(added)==15 and len(filings)==40 and added.keys().isdisjoint(filings), "unexpected originals")
    docs = originals.sources(filings, added)
    dates, facts = {}, []
    grouped = defaultdict(lambda: defaultdict(list))
    inventory = Counter()
    for acc, stamp in sorted(docs.items()):
        start, obs = _read_document(originals.source_bytes(acc, stamp), annual[acc], inventory)
        dates[acc] = start
        for kind, lo, hi, tag, tax, usd, decimals in obs:
            facts.append((acc, kind, lo, hi, tag, tax, usd, decimals))
            grouped[acc, kind, lo, hi][tag].append((tax, usd, decimals))
    metadata = dict(files=len(docs), archived_predecessors=len(added), submissions=len(annual),
                    observations=dict(inventory), distinct_us_gaap_tags=len({row[4] for row in facts}),
                    document_hashes={acc: stamp["sha256"] for acc, stamp in sorted(docs.items())},
                    observation_sha256=reference.signature(facts))
    return annual, changes, dates, facts, grouped, metadata


def install(db, annual, changes, dates, facts):
    db.execute("""
        CREATE TEMP TABLE annual_history(acc VARCHAR,cik VARCHAR,period DATE,ready TIMESTAMP,
                                         annual_start DATE,available BOOLEAN);
        CREATE TEMP TABLE filing_corrections(cik VARCHAR,period DATE,ready TIMESTAMP);
        CREATE TEMP TABLE consolidated_facts(acc VARCHAR,period_kind VARCHAR,start_day DATE,end_day DATE,
                                              tag VARCHAR,taxonomy INTEGER,usd HUGEINT,precision_label VARCHAR)""")
    db.executemany("INSERT INTO annual_history VALUES (?,?,?,?,?,?)",
                   [(a, s["cik"], s["period"], s["ready"][:-1], dates.get(a), a in dates)
                    for a, s in annual.items()])
    db.executemany("INSERT INTO filing_corrections VALUES (?,?,?)",
                   [(c, d, m["ready"][:-1]) for (c,d), records in changes.items() for m in records])
    sql = "INSERT INTO consolidated_facts SELECT " + ",".join("unnest(?)" for _ in range(8))
    for offset in range(0, len(facts), 4096):
        db.execute(sql, [list(column) for column in zip(*facts[offset:offset+4096], strict=True)])
    _check(db.execute("SELECT count(*) FROM consolidated_facts").fetchone()[0] == len(facts), "fact count")


def _keys(tool, rows):
    _check(tool == COMPARATIVE, "unrecognized tool")
    return [[row[0], row[3]] for row in rows]


def _classify(cmp, orig):
    if not cmp:
        return "original_only"
    if not orig:
        return "comparative_only"
    both = cmp + orig
    if any(x[1] is None for x in both):
        return "unreadable"
    if len({x[1] for x in cmp}) > 1 or len({x[1] for x in orig}) > 1:
        return "conflict"
    labels = {x[2] for x in both}
    if None in labels or len(labels) != 1:
        return "precision_mismatch"
    return "same" if cmp[0][1] == orig[0][1] else "different"


def summarize(acc, old, start, end, grouped):
    counts, changes = Counter(), []
    for kind, lo in (("duration", start), ("instant", end)):
        comparative = grouped.get((acc, kind, lo, end), {})
        original = grouped.get((old, kind, lo, end), {})
        for tag in sorted(original.keys() | comparative.keys()):
            x, y = comparative.get(tag, []), original.get(tag, [])
            state = _classify(x, y)
            counts["item_count"] += 1
            if state in ("same", "different"):
                counts["comparable"] += 1
                counts["different_edition"] += len({v[0] for v in x+y}) > 1
                if state == "different":
                    counts["changed"] += 1
                    changes.append(dict(period_kind=kind, tag=tag, decimals=x[0][2],
                                        original_edition=min(r[0] for r in y),
                                        comparative_edition=min(r[0] for r in x), original_usd=y[0][1],
                                        comparative_usd=x[0][1], difference_usd=x[0][1]-y[0][1]))
            else:
                counts[state] += 1
    if not counts:
        return None
    return (*[counts[k] for k in COUNTS], json.dumps(changes, separators=(",", ":")))


def recompute(keys, at, annual, changes, dates, grouped):
    """Match the actual latest earlier report before checking file availability or corrections."""
    out = []
    def held(cik, end):
        return any(x["ready"] <= at for x in changes.get((cik,end), ()))
    for pos, (cik, acc) in enumerate(keys, 1):
        current = annual[acc]
        _check(current["ready"] <= at and current["cik"] == cik, "unavailable parent report")
        prior = max((doc for doc in annual.values() if doc["cik"] == cik and doc["ready"] <= at
                     and doc["period"] < current["period"]),
                    key=lambda doc: (doc["period"], doc["ready"], doc["accession"]), default=None)
        old = prior["accession"] if prior else None
        end = date.fromisoformat(prior["period"]) if prior else None
        available = old in dates if old else None
        h1 = held(cik, current["period"])
        h2 = held(cik, prior["period"]) if prior else False
        stats = None
        if prior is None:
            state = "no_predecessor"
        elif h1 or h2:
            state = "pending_correction"
        elif not available:
            state = "original_unavailable"
        else:
            stats = summarize(acc, old, dates[old], end, grouped)
            state = "available" if stats else "no_eligible_facts"
        out.append((pos, cik, acc, old, end, available, h1, h2, state, *(stats or (None,)*10)))
    return out


class Backend(Previous):
    def __init__(self, portable_dir=None):
        # The signed projection avoids loading source_xml BLOBs into DuckDB.
        super().__init__(portable_dir or SCRIPTS / "portable_staging")
        try:
            self.queries.update(SQL)
            self.scoped.update(SCOPED)
            self.sql_hashes.update(SQL_HASHES)
            self.scoped_hashes.update(SCOPED_HASHES)
            self.annual, self.changes, self.dates, facts, self.grouped, self.receipt = evidence()
            install(self.db, self.annual, self.changes, self.dates, facts)
            self.source_hashes["longscan_facts"] = self.receipt["observation_sha256"]
            self.source_hashes["longscan_receipt"] = HISTORY_RECEIPT
            self.source_hashes["longscan_scope_sql"] = reference.signature(sorted(SCOPED_HASHES.items()))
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
        expected = recompute(keys, at, self.annual, self.changes, self.dates, self.grouped)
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
    COMPARATIVE: (
        "按公司编号升序列出各公司当时最新可读的年报、期末、申报号、股票代码、可读时间和更正状态。"
        "再按原序核对本期列出的上年比较数与上年首次申报的原值。仅比较同公司、相同上年期末或完整财年、"
        "同名美国会计准则标签、同精度的无维度合并美元金额。统计可比项、不同值、单侧缺项、不可解析项、"
        "同侧冲突和精度不一致项。另列跨标签版本的可比项数，以及每个不同值的标签、期间类型、精度、版本、"
        "原值、比较数和比较数减原值。缺少原件、已有更正或无合格事实时保留公司并说明原因。",
        "In CIK order, show each issuer's latest available annual report, period end, accession, symbol, availability "
        "and amendment status. In that order check the prior-year comparisons against the original annual filing. "
        "Match consolidated USD facts without dimensions by issuer, prior year end or full fiscal year, US GAAP "
        "tag name and reported precision. Count comparable, different, one-sided, unreadable, conflicting and "
        "precision-mismatched items. Count matches across taxonomy editions separately. For each different value "
        "give the tag, period type, precision, editions, original, comparative and comparative minus original. "
        "Keep rows with missing originals, amendments or no eligible facts and give the reason."),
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
    # Deduplicate repeated requests. An issuer may have several current annual reports in the month.
    states, counts, versions = Counter(), Counter(), Counter()
    records = []
    for row in sorted(distinct_rows.values(), key=lambda r: (r[1], r[2])):
        states[row[8]] += 1
        data = dict(zip(COLUMNS[COMPARATIVE], row, strict=True))
        data.pop("list_position")
        if row[8] == "available":
            diffs = json.loads(row[-1])
            data["differences"] = diffs
            counts.update({key: data[key] for key in COUNTS})
            for item in diffs:
                group = ("same_edition" if item["original_edition"] == item["comparative_edition"]
                         else "cross_edition")
                versions[group] += 1
        records.append(data)
    return dict(distinct_observed_reports=len(records), states=states,
                with_both_files=sum(x["prior_file_available"] is True for x in records),
                both_files_no_hold=sum(x["prior_file_available"] is True and not x["prior_held"]
                                       and not x["current_held"] for x in records),
                distinct_report_totals=counts, difference_editions=versions, reports=records)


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
                    outcomes[t][row[8]] += 1
                    pair = tuple(row[1:9])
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
                               accessible_pairs=sum(r[8]=="available" for r in second["rows"]),
                               comparable_items=sum(r[10] or 0 for r in second["rows"]),
                               differing_items=sum(r[11] or 0 for r in second["rows"]),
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
                                             "output encoding or XML loading. Detail SQL builds difference JSON.",
                                    setup="Includes XML decoding, in-memory row loading and source checks."),
                    actions=actions, cache_measured=False, parent_reexecuted=recompute_parent,
                    results=stats, ordered_check_sha256=evidence.hexdigest(), source_hashes=engine.source_hashes,
                    parent_sql_hashes={t: engine.sql_hashes[t] for t in by_parent}), checks
    finally:
        engine.close()


def contracts():
    tool = COMPARATIVE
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
                dates="Choose the latest visible earlier fiscal end before checking file availability. "
                      "Display missing earlier files and known amendments, do not substitute another year.",
                facts="Every inline nonFraction US GAAP local tag without dimensions in monetary USD contexts. "
                      "Match the earlier report's exact issuer, instant or full fiscal-year dates. Other units, "
                      "extensions, segments and interim facts are outside this comparison.",
                matching="Union by period kind and US GAAP local tag. Consolidate identical repeats. "
                         "Classify one-sided, unreadable or non-integral dollar observations, same-side conflicting "
                         "values and incompatible or unknown decimals first. Compare only remaining pairs.",
                limits="Matching labels and precision do not prove identical accounting policies. "
                       "Taxonomy editions can differ. Amount differences do not establish restatement or cause.",
                signs="Difference in integer USD equals current-file comparative minus earlier-file original.",
                templates="Use longscan.reports.text(child,portfolio,{},at) to include portfolio and UTC clock.")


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
                 indexes.OUT / "summary.json", *PATHS.values()]:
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
