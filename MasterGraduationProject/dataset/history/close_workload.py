"""Offline closeout checks for the *development* workload and business catalog.

From dataset/history with the project Python 3.12:
    python -B -X utf8 close_workload.py [--write]

No generator, remote read, cache simulation or new request dispatch. --write
creates exactly one report, and refuses to replace differing evidence.
"""
import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import zlib

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
MONTH = RESULTS / "scale_feb_v5"
OUT = RESULTS / "close_workload_v14.json"
BASE = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/unified_20261228/releases/"
HOSTS = ("gpu04", "gpu05")
CATALOGS = ("relations", "longscan", "seasonal", "briefing", "revisit", "followup", "duties")
NUMBERED = ("unified_feb_v1", "expanded_feb_v2", "live_feb_v3", "chain_feb_v4", "scale_feb_v5")
EXTRA = "continuity/sql/finance_history.sql"
PIN = "597871f24c65050f0e8a0201fa184dfbba2177238ca80eef2de4d71055941a16"
SQL_FOLDERS = ("business", "chain", "scale", "continuity", "affinity", *CATALOGS)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canon(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def checked_path(root, name):
    require(isinstance(name, str) and name and "\\" not in name and ":" not in name
            and all(part not in ("", ".", "..") for part in name.split("/")), "invalid member name")
    path = root / name
    require(path.resolve().is_relative_to(root) and path.is_file(), "missing or external member " + name)
    return path


def check_receipt(record, version):
    index = record["index"]
    fingerprint = sha(canon(index).encode())
    require(index.get("version") == version and set(index["files"]) == set(HOSTS), "version or shard")
    if version == 14:
        require(fingerprint == PIN, "v14 receipt changed")
    expected = []
    for host in HOSTS:
        files = index["files"][host]
        require(files and all(type(n) is int and n >= 0 and len(h) == 64 for n, h in files.values()),
                "invalid file metadata")
        expected.append(dict(host=host, path=BASE + fingerprint, files=len(files),
                             bytes=sum(n for n, _ in files.values()), index_sha256=fingerprint))
    require(sorted(record["receipts"], key=lambda v: v["host"]) == expected, "receipt disagreement")
    return fingerprint


def distributions():
    # v6 has separate business and cache receipts. Rolling inputs precede v3
    # and lack a numeric release ID. Keep both distinctions in the report.
    paths = [(None, "rolling_inputs_jan31/distribution.json")]
    paths.extend((n, d + "/distribution.json") for n, d in enumerate(NUMBERED, 1))
    paths += [(6, "continuity_distribution.json"), (6, "cache_order_feb_v5/distribution.json"),
              (7, "policy_distribution.json")]
    paths.extend((n, d + "_distribution.json") for n, d in enumerate(CATALOGS, 8))
    unique, sql, receipts = {}, defaultdict(list), []
    for version, rel in paths:
        path = RESULTS / rel
        record = read(path)
        key = check_receipt(record, version)
        for host, members in record["index"]["files"].items():
            for name, pair in members.items():
                if name not in unique:
                    p = checked_path(ROOT, name)
                    unique[name] = [p.stat().st_size, digest(p)]
                require(pair == unique[name], "local member differs: " + name)
                if name.endswith(".sql"):
                    sql[name].append([version, host])
        receipts.append(dict(file="results/" + rel, version=version, index_sha256=key, sha256=digest(path),
                             shards={r["host"]: [r["files"], r["bytes"]] for r in record["receipts"]}))
    entries = sum(n for r in receipts for n, size in r["shards"].values())
    return dict(numbered_versions=sorted({v for v, _ in paths if v}), records=receipts,
                host_receipts=2 * len(paths), file_entries=entries, unique_local_paths=len(unique),
                remote_checked_now=False), dict(sql)


def verify_pins(base, pins):
    for name, spec in pins.items():
        expected = spec if isinstance(spec, str) else spec["sha256"]
        require(digest(checked_path(base, name)) == expected, "source changed: " + name)


def registry():
    """Follow the seven cumulative catalogs and their saved evidence manifests."""
    prior, catalogs, manifests = {}, [], {}
    for version, group in enumerate(CATALOGS, 8):
        path = RESULTS / (group + "_catalog.json")
        meta = read(path)
        require(meta["count"] == 50101 and meta["new_requests"] == 0 and meta["cache_measured"] is False,
                "changed scope: " + group)
        verify_pins(ROOT, meta["inputs"])
        for name in meta["inputs"]:
            if name.endswith("/manifest.json") and not name.startswith("results/scale_feb_v5/"):
                m = ROOT / name
                evidence = read(m)
                verify_pins(ROOT, evidence.get("inputs", {}))
                verify_pins(m.parent, evidence.get("files", evidence))
                manifests[m.parent.name] = digest(m)
        paths = {k: v["steps"] if version > 8 else [v["parent"], v["child"]]
                 for k, v in meta["paths"].items()}
        require(all(paths.get(k) == steps for k, steps in prior.items()), "earlier path changed")
        require(all(len(p) in (1, 2) and p[-1] == k and len(set(p)) == len(p) for k, p in paths.items()),
                "invalid extension path")
        pairs = {(p[0], k) for k, p in paths.items() if len(p) == 2}
        if version > 8:
            actual = [(p, k) for p, goals in meta["followups"].items() for k in goals]
            require(len(paths) + 74 == meta["business_sql"] and meta["original_business_sql"] == 74
                    and set(actual) == pairs and len(actual) == len(pairs) == meta["followup_goals"]
                    and set(paths) - prior.keys() == set(meta["new_goals"]), "catalog counts")
        catalogs.append(dict(version=version, file=path.relative_to(ROOT).as_posix(), sha256=digest(path),
                             extensions=len(paths), followups=len(pairs)))
        prior = paths
    require(len(prior) == 35 and len(pairs) == 30 and len(manifests) == 20, "incomplete catalog lineage")
    return prior, catalogs, manifests


def inventory(shards):
    paths, versions, evidence = registry()
    sql = {p.relative_to(ROOT).as_posix(): digest(p) for folder in SQL_FOLDERS
           for p in (ROOT / folder).rglob("*.sql")}
    require(set(sql) == set(shards) and len(sql) == len(set(sql.values())) == 110, "SQL file set")
    helper = sql.pop(EXTRA)
    require(read(RESULTS / "continuity_finance/summary.json")["code"][EXTRA] == helper, "helper lineage")
    env = read(MONTH / "dual/environment.json")
    tools = {h: k for host in HOSTS for k, h in env[host]["sql_hashes"].items()}
    calls = read(MONTH / "dual/summary.json")["calls_by_script"]
    require(len(tools) == 74 and set(tools.values()) == set(calls) and set(tools) <= set(sql.values()),
            "executed SQL")
    # Financial queries use a filings/ prefix. Three other goals were
    # published with names that differ from their SQL file stems.
    aliases = {"after_peak": "peak_after", "return_visit": "peak_second_week",
               "peak_context": "peak_weekday_context"}
    catalog = {}
    for name, checksum in sorted(sql.items()):
        stem = Path(name).stem
        goal = tools.get(checksum) or aliases.get(stem, stem.replace("reports_", "filings/", 1)
                                                  .replace("filings_", "filings/", 1))
        require(goal not in catalog and goal in calls.keys() | paths.keys(), "unknown SQL mapping: " + name)
        item = dict(sql=name, sha256=checksum, distributed=shards[name], v5_calls=calls.get(goal, 0))
        if goal in paths:
            item["extension_path"] = paths[goal]
        catalog[goal] = item
    require(set(catalog) == calls.keys() | paths.keys() and len(catalog) == 109
            and all(p[0] in catalog for p in paths.values()), "business catalog")
    return dict(business_sql=len(catalog), executed_v5=len(calls), later_extensions=len(paths),
                optional_followups=versions[-1]["followups"], catalogs=versions,
                supporting_manifests=evidence, excluded_evidence_only=dict(file=EXTRA, sha256=helper),
                scripts=catalog)


def verify_blocks(data, blocks, total):
    # Each member in trace.jsonl.gz is an original dispatch block. Hash the
    # compressed member itself, including its header and footer, before moving on.
    pos = count = 0
    for entry in blocks:
        require(entry["start"] == count and entry["count"] == min(128, total - count) > 0,
                "block range")
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        start = pos
        lines = 0
        while not decoder.eof:
            block = data[pos:pos + 65536]
            require(block, "truncated trace")
            lines += decoder.decompress(block).count(b"\n")
            pos += len(block) - len(decoder.unused_data)
        require(entry["sha256"] == sha(data[start:pos]) and lines == entry["count"], "block digest or rows")
        count += lines
    require(count == total and pos == len(data), "unaccounted trace bytes or rows")


def profiles():
    base = read(RESULTS / "unified_feb_v1/users.json")
    members = read(MONTH / "users.json")
    require(members["inherited"] == read(RESULTS / "chain_feb_v4/users.json"), "old users changed")
    require({u["user"] for u in base} == set(members["inherited"]["inherited"]), "missing role")
    waves = [members["inherited"]["additional"]] + members["additional"]
    users = {r["user"]: r for r in base}
    membership = {}
    for n, profile in enumerate(waves):
        ids = {r["user"] for r in profile["users"]}
        require(len(ids) == len(profile["users"]) == 60 and users.keys().isdisjoint(ids)
                and ids == {d["user"] for d in profile["desks"]} == set(profile["roles"]), "user wave")
        users.update({r["user"]: r for r in profile["users"]})
        membership.update(dict.fromkeys(ids, n))
    require(len(users) == 780, "user count")
    return users, membership


def rosters():
    from expanded.wiki import DEFAULT_ROOT, duckdb
    from expanded.scopes import roster
    groups = read(MONTH / "objects.json")
    original = roster(DEFAULT_ROOT)
    wiki = groups["wiki"]
    require({k: sorted(v) for k, v in original.items()} ==
            {k: ids for k, ids in wiki.items() if k not in ("extension", "universe", "cohort")},
            "opening page membership")
    seen = set(wiki["all"])
    with duckdb.connect(":memory:", config={"threads": 1}) as db:
        for label, folder, stem in (("extension", "live", "objects"),
                                    ("universe", "chain", "universe"), ("cohort", "scale", "universe")):
            parent = RESULTS / (folder + "_sources")
            meta = read(parent / (stem + "_manifest.json"))
            spec = meta["tables"]["pages"]
            source = checked_path(parent, spec["file"])
            require(digest(source) == spec["sha256"], "page projection")
            ids = [n for n, in db.execute("select page_id from read_parquet(?) order by page_id",
                                          [str(source)]).fetchall()]
            require(len(ids) == len(set(ids)) == 50000 and seen.isdisjoint(ids) and wiki[label] == ids,
                    "extension overlap or drift")
            seen.update(ids)
    require(groups["filings"] == read(RESULTS / "live_sources/finance.json")["groups"], "companies")
    return {(scope, key): frozenset(ids) for scope in ("wiki", "filings")
            for key, ids in groups[scope].items()}


def instant(stamp):
    now = datetime.fromisoformat(stamp.removesuffix("Z"))
    require(stamp == now.isoformat() + "Z" and now.tzinfo is None and (now.year, now.month) == (2025, 2),
            "UTC February arrival")
    return now


def permission(r, trace, now, rules):
    allowed = any(t == r["tenant"] and d == r["scope"] and lo <= now < hi for t, d, lo, hi in rules)
    require((trace["status"] == "denied") == (not allowed), "denial mismatch")
    if not allowed:
        first, = trace["steps"]
        require(first["status"] == "denied" and first["verified"] is True
                and first["verification"] == "tenant_policy" and first["rows"] == first["columns"] == []
                and first["snapshot"] == "" and first["sql_calls"] == 0 and "bindings" not in first,
                "data after denial")
    return allowed


def check_context(r, parent):
    action = r["action"]
    if parent is None:
        require(r["parent"] is None and action in ("periodic", "independent"), "absent parent")
        return
    require(parent["id"] == r["parent"] and parent["at"] < r["at"] and parent["parent"] is None
            and all(r[k] == parent[k] for k in ("tenant", "scope", "object", "session", "user", "language")),
            "parent identity, order or scope")
    if action == "resend":
        require(all(canon(r[k]) == canon(parent[k]) for k in ("text", "intent", "steps", "params", "mode")),
                "resend changed")
    else:
        require(action == "follow_current" and all(k in r["params"] and canon(r["params"][k]) == canon(v)
                for k, v in parent["params"].items()), "follow-up settings")


def ordered_input(scope, first, second):
    require(first["status"] == "ok" and first["rows"] and second["snapshot"] == first["snapshot"],
            "empty or different parent snapshot")
    if scope == "wiki":
        require(second["bindings"]["page_ids"] == [row[0] for row in first["rows"]]
                and second["source_rows_sha256"] == first["reference_sha256"], "page order")
    else:
        require(second["bindings"]["reports"] == [row[:2] for row in first["rows"]], "issuer/report order")


def filing_result(r, step, now, members, facts):
    """Recompute the original eight filing tools from the local 40-report projection.

    The additional fifteen prior reports deliberately do not enter this source.
    Four rank-dependent financial details use the separate replay.audit checker.
    """
    from chain.check import FIN, sec
    from live.generate import params_for
    docs, amendments, questions, known = facts
    selected = [doc for doc in docs if doc[1] in members and doc[4] <= now]
    visible = sorted((a, ready, sorted(t for t in amendments.get(a, ()) if t <= now))
                     for a, _, _, _, ready in selected)
    signature = sec.reference.signature
    portfolio = signature([datetime(2025, 2, 1), r["object"], sorted(members)])
    token = signature([FIN["source"], portfolio, visible])
    require(step["portfolio_sha256"] == portfolio and step["snapshot"] == f"filings-v2/{now.date()}/{token}"
            and step["visible_reports"] == len(visible)
            and step["pending_corrections"] == sum(bool(v[-1]) for v in visible), "filing visibility")
    if step["verification"] == "python_filing_facts":
        name = step["tool"].split("/")[-1]
        args = sec._bind(name, params_for(r, step["tool"]), r["at"], r["tenant"])
        expected = sec.reference.answers((selected, amendments, questions, known), args)[name]
        wire = [[sec._json_cell(v) for v in row] for row in expected]
        require(canon(step["rows"]) == canon(wire) and signature(expected) == step["reference_sha256"],
                "filing result")


def wiki_version(r, step, now, revisions):
    rev = bisect_right(revisions, now)
    obj = r["object"]
    day = now.date()
    expected = f"daily/{obj}/{day}" if r["mode"] == "daily" else f"arrival/{obj}/{day}/{rev}"
    if obj in ("extension", "universe", "cohort"):
        source = f"wiki-{obj}-v1/{day}"
    elif step["verification"] == "revision_pair_reference":
        source = f"wiki-pairs/{day}"
    else:
        tag = "wiki-live" if step["verification"] == "independent_explicit_relations" else "wiki-p325-v2"
        source = f"{tag}/{day}/revision-events-{rev}"
    require(step["snapshot"] == expected and step["input_snapshot"] == source, "revision visibility")


def trace_check(rows, trace, summary, users, groups, scripts):
    from chain.check import _revision_times, _financial_facts, _digest
    rules = [(t, d, datetime.fromisoformat(lo), datetime.fromisoformat(hi))
             for t, d, lo, hi in read(RESULTS / "filing_business_v1.json")["report"]["rules"]]
    branches = read(MONTH / "policy.json")["branches"]
    revisions, facts = _revision_times(), _financial_facts()
    seen, sessions, periodic = {}, set(), set()
    activity, links, proof, denials, paths, amounts = (Counter() for _ in range(6))
    c = Counter()
    last = ("", "")
    for r, t in zip(rows, trace, strict=True):
        now = instant(r["at"])
        key = r["at"], r["id"]
        require(last < key == (t["at"], t["id"]) and r["id"] not in seen, "order or trace")
        last = key
        uid = r["user"]
        require(all(users[uid][k] == r[k] for k in ("tenant", "scope", "language")), "user profile")
        members = groups[r["scope"], r["object"]]
        parent = seen.get(r["parent"])
        check_context(r, parent[0] if parent else None)
        allowed = permission(r, t, now, rules)
        if parent:
            prev, status = parent
            links[prev["action"] + "/" + r["action"]] += 1
            c["cross_day_children"] += r["at"][:10] != prev["at"][:10]
            c["followups_to_empty"] += r["action"] == "follow_current" and status == "empty"
            c["followups_to_denied"] += r["action"] == "follow_current" and status == "denied"
            c["permission_changed_children"] += (status == "denied") == allowed
        else:
            require(r["session"] not in sessions, "duplicate root")
            sessions.add(r["session"])
        if r["action"] == "periodic":
            require(users[uid]["calendar"] and (uid, now.day) not in periodic, "extra subscription")
            periodic.add((uid, now.day))
        seen[r["id"]] = (r, t["status"])
        activity[uid] += 1
        if not allowed:
            denials[r["tenant"] + "/" + r["scope"]] += 1
            continue
        first = t["steps"][0]
        if r["intent"] in branches and first["status"] == "ok":
            ordered_input(r["scope"], first, t["steps"][1])
            paths[r["scope"]] += 1
        for s in t["steps"]:
            require(s["sql_calls"] == 1 and s["verified"] is True and s["sql_sha256"] == scripts[s["tool"]]["sha256"]
                    and s.get("origin_tenant", r["tenant"]) == r["tenant"], "SQL lineage")
            proof[s["verification"]] += 1
            col = "page_id" if r["scope"] == "wiki" else "cik"
            if col in s["columns"]:
                pos = s["columns"].index(col)
                require(all(row[pos] in members for row in s["rows"]), "output outside roster")
                c["direct_id_rows"] += len(s["rows"])
            if r["scope"] == "filings":
                filing_result(r, s, now, members, facts)
            else:
                wiki_version(r, s, now, revisions)
                require(_digest(s["rows"]) == s["reference_sha256"], "row checksum")
            if s["tool"] == "filings/capital_change_for_reports":
                amounts["calls"] += 1
                amounts["missing_all_amounts"] += all(x is None for row in s["rows"] for x in row[4:])
    require(activity.keys() == users.keys() and sum(activity.values()) == summary["requests"] == 50101,
            "missing users or requests")
    require(periodic == {(uid, day) for uid, u in users.items() if u["calendar"] for day in range(1, 29)},
            "missing subscriptions")
    require(proof.total() == summary["sql_calls"] and denials.total() == summary["status"]["denied"]
            and paths.total() == summary["dependent"]["executed"], "call totals")
    return dict(checked_requests=len(seen), sessions=len(sessions), linked_children=links.total(),
                parent_child=dict(links), calendar_users=len(periodic) // 28, subscriptions=len(periodic),
                actions=Counter(r["action"] for r in rows), scope=Counter(r["scope"] for r in rows),
                tenants=Counter(r["tenant"] for r in rows), denials=denials, check_by_step=proof,
                actual_ordered_dependencies=paths, original_financial_gaps=amounts, **c)


def remeasure(rows, waves):
    # Do not use quality.verify(), which reconstructs requests and writes
    # files. Retain the original denominators and compressed prior index.
    from scale import quality, replay
    expected = read(MONTH / "quality.json")
    verify_pins(ROOT, expected["code"])
    path = MONTH / "precedents.jsonl.gz"
    require(digest(path) == expected["precedents_sha256"], "precedent checksum")
    stream = replay.stream(MONTH / "dual/trace.jsonl.gz")
    records = list(quality.compact(rows, stream, waves))
    for v in expected["levels"]:
        view = [(r, t) for r, t in records if r["wave"] <= v["wave"]]
        require(len(view) == v["count"] and len({r["user"] for r, _ in view}) == v["users"],
                "wave count")
        metrics, examples = quality.measure(view, details=len(view) == len(records))
        require(all(metrics["panels"][key] == value for key, value in v["panels"].items()),
                "nested measurements")
    require(len(view) == len(rows) and all(expected[k] == v for k, v in metrics.items()),
            "month counts")
    require(all(x == y for x, y in zip(replay.stream(path), examples, strict=True)), "precedents")
    require(quality.check_independent(metrics["panels"], len(rows)) == expected["independent"],
            "independent rank counts")
    return dict(waves=len(expected["levels"]), matched_precedent_records=len(examples),
                counts=metrics["panels"]["all"], measured_cache_hits=False)


def closeout():
    from scale import replay
    distributions_checked, shards = distributions()
    catalog = inventory(shards)
    users, waves = profiles()
    groups = rosters()
    rows, trace, summary = replay.audit()
    require(summary["no_application_cache"] and summary["distributed"], "wrong replay scope")
    verify_blocks((MONTH / "dual/trace.jsonl.gz").read_bytes(), summary["blocks"], len(rows))
    checked = trace_check(rows, trace, summary, users, groups, catalog["scripts"])
    totals = {k: summary[k] for k in ("status", "requests_with_null_cells", "multi_step_executed",
              "dependent", "old_results_reproduced", "ordered_result_sha256", "sql_calls", "calls_by_host")}
    totals.update(checked)
    totals.update(users=len(users), intents=len(set(r["intent"] for r in rows)),
                  distinct_texts=len(set(r["text"] for r in rows)), blocks=len(summary["blocks"]),
                  roster_sizes={domain: {k: len(v) for (d, k), v in groups.items() if d == domain}
                                for domain in ("wiki", "filings")})
    precedents = remeasure(rows, waves)
    pins = {p.relative_to(ROOT).as_posix(): digest(p) for p in
            [Path(__file__).resolve(), ROOT / "test_close_workload.py", RESULTS / "filing_business_v1.json",
             MONTH / "manifest.json", MONTH / "quality.json", MONTH / "dual/summary.json",
             MONTH / "dual/environment.json", MONTH / "dual/trace.jsonl.gz",
             MONTH / "requests.jsonl.gz", MONTH / "bindings.jsonl.gz", MONTH / "objects.json",
             MONTH / "users.json", MONTH / "policy.json", MONTH / "precedents.jsonl.gz"]}
    return dict(status="development_offline_checks_passed", formal_release=False,
                official_million_draw=False, generated_new_requests=0, remote_calls=0,
                scope="scale_feb_v5 deterministic February 2025 UTC, original no-cache distributed trace",
                inputs=pins, distributions=distributions_checked, catalog=catalog,
                workload=totals, business_precedents=precedents,
                evidence=[
                    "Rehashed local indexed files, original dispatch blocks and host receipt metadata. "
                    "These are historical receipts, not live server reads.",
                    "Rechecked ordered public requests, bindings, typed outputs, versions, permissions, "
                    "rosters, actual rank consumption, per-step reference digests and nested counts.",
                    "Recomputed all financial calls and nonempty rank-dependent chains from signed projections "
                    "using the existing Python references. Other Wikimedia results rely on their original "
                    "reference comparisons plus current contract and row hash checks.",
                    "Checked the 35 later SQL paths against their archived catalogs and supporting files. "
                    "None were added to the 74-script stream. finance_history.sql is evidence only."
                ],
                open_items=[
                    "No new full SQL execution, historical-site validation, human semantic signoff, "
                    "autonomous agent run, or timing and cache-performance acceptance.",
                    "Constructed arrivals and users do not establish production frequencies. "
                    "The observed page groups are not a representative random sample.",
                    "An explicit follow-up refreshes the ranking. A parent link does not establish "
                    "prior successful delivery, answer consumption or tracking the same ranked entities.",
                    "Any change to the task, scope, data version, permission or snapshot requires a new "
                    "validated input and corresponding results. Keep later evidence out of v5 scores."
                ])


def save_once(path, report):
    data = (json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False) + "\n").encode()
    if path.exists():
        require(path.read_bytes() == data, "report differs; kept original")
    else:
        with path.open("xb") as dest:
            dest.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = closeout()
    if args.write:
        save_once(OUT, result)
    elif OUT.exists():
        require(read(OUT) == result, "archived result differs")
    print(result["status"], result["catalog"]["business_sql"], result["workload"]["checked_requests"])
