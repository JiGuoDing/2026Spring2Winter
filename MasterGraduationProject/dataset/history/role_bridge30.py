"""Audit missing bodies using version-linked metadata only. Never change a frame.

Run with --extract once on the local, already decoded rosters and events.
--save or --check recomputes the review from small, immutable projections.
"""
from collections import Counter, defaultdict
from pathlib import Path
import csv
import gzip
import hashlib
import json
import sys

HERE = Path(__file__).resolve().parent
PRIVATE = HERE / "private"
HOME = PRIVATE / "tail3108"
REPORTS = HERE / "results"
PARTS = HOME / "role_bridge30_sources.json.gz"
DETAIL = HOME / "role_bridge30.jsonl.gz"
OUT = REPORTS / "role_bridge30.json"
WINDOW = ("2025-01-01 00:00:00", "2025-02-01 00:00:00", "2025-03-01 00:00:00")
FOOTER = "2025-02-01 09:31:21"
INPUTS = {
    "missing_follow29": "0716525768d92d0717ee913728c3a825e2f6a53d82d007c6f46ccc7eda495d6b",
    "missing_feb29": "074c24f43738b40ba0ff65b68c521c58d6809b5db57ebc3c8bc874de9f09203d",
    "missing_directive29": "819b7879a627cae959e63de2f6f3a9673b2bb9861d08905492ff00df2c5d842a",
    "feb_targets29": "b3bf0aab87ae83b1344c2f4e4d4261ac1353822abc55d82ca32be254dc92e14d",
    "frame_after29": "6b383c6ef2e5163a9a0976516b90451cecdd5fdf466a3ac5014b26e68bfddc76",
    "tail_recovery3108": "2d5b80fa9769ee5b1cbefa446f17226a9ac565319922ebbb6df2db757b58fba2",
}
ROSTERS = {
    "jan": ("roster_jan23/stage_36688", "26468c6be4695f5ca06e946d476e372b704309b36a5e2e874f07df75f32a2c95"),
    "feb": ("roster/stage_60408", "34db6f0416535c8200be651501339ab0da8222170a90d949810d3547a33ad08a"),
}
MONTHS = {
    "jan": ("2025-01", "60222498cdd78d41425d27ae40522770a76f8f162d1a70cb2c181fa0185650b6"),
    "feb": ("2025-02", "3ea18247a0595f2dfacc79f93c7a723234d64b278c3a3c8556262cea8a17952e"),
}
# Include other owners of the same revision and of the same main-space name.
# file_row_number is local to its parquet part and starts at zero.
PAGE_QUERY = """
select regexp_extract(replace(filename, chr(92), '/'), '[^/]+$') as part,
       file_row_number as row_no, page_id, ns, title, rev, nbytes, is_redirect, is_wikitext
from read_parquet(?, filename=true, file_row_number=true)
where page_id in (select unnest(?)::bigint)
   or rev in (select unnest(?)::bigint)
   or (ns=0 and title in (select unnest(?)::varchar))
order by page_id,part,row_no
"""
EVENT_QUERY = """
select source_row, entity, action, ts::varchar ts, page_id, title, ns,
       created::varchar created, rev, parent, nbytes, content_hash
from read_parquet(?)
where ts >= ?::timestamp and ts < ?::timestamp
and (page_id in (select unnest(?)::bigint)
   or rev in (select unnest(?)::bigint)
   or parent in (select unnest(?)::bigint)
   or (ns=0 and title in (select unnest(?)::varchar)))
order by ts,source_row
"""


def require(cond, detail):
    if not cond:
        raise ValueError(detail)


def encode(item):
    return (json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def bound(path, expected):
    require(sha(path) == expected, f"source changed {path.name}")
    return path


def write_once(path, data, save):
    if save and not path.exists():
        with path.open("xb") as f:
            f.write(data)
    require(path.read_bytes() == data, "different result " + path.name)


def json_gz(path, expected):
    with gzip.open(bound(path, expected)) as src:
        return json.load(src)


def records(path, expected):
    with gzip.open(bound(path, expected)) as src:
        return list(map(json.loads, src))


def unique(rows, field="page_id"):
    result = {}
    for row in rows:
        k = row[field]
        require(k not in result, ("not unique", field, k))
        result[k] = row
    return result


def inputs():
    docs = {n: json.loads(bound(REPORTS / (n + ".json"), h).read_bytes()) for n, h in INPUTS.items()}
    pre = unique(records(HOME / "missing_follow29.jsonl.gz", docs["missing_follow29"]["details_sha256"]))
    post = unique(r for r in records(HOME / "missing_feb29.jsonl.gz", docs["missing_feb29"]["details_sha256"])
                  if r["prior"] == "no_index_entry")
    flags = unique(records(HOME / "missing_directive29.jsonl.gz", docs["missing_directive29"]["details_sha256"]))
    jan = json_gz(HOME / "missing_follow29_source.json.gz", docs["missing_follow29"]["source_sha256"])
    targets = unique(r for r in json_gz(HOME / "feb29/targets.json.gz", docs["feb_targets29"]["target_sha256"])
                     if r["page_id"] in pre)
    f = HOME / "january_ordinary.csv.gz"
    with gzip.open(bound(f, docs["tail_recovery3108"]["inputs"][f.relative_to(HERE).as_posix()]), "rt", encoding="utf8") as src:
        stub = unique(dict(r, page_id=int(r["page_id"])) for r in csv.DictReader(src) if int(r["page_id"]) in pre)
    require(len(pre) == 132 and pre.keys() == post.keys() == flags.keys() == targets.keys() == stub.keys(), "132 fixed IDs")
    require(len(unique(pre.values(), "rev")) == len(unique(targets.values(), "title")) == 132, "duplicated heads")
    for k, r in pre.items():
        require(r["rev"] == post[k]["rev"] == flags[k]["rev"] == targets[k]["rev"] == int(stub[k]["rev"]), "head")
    require(ROSTERS["jan"][1] == docs["missing_follow29"]["roster"], "January manifest")
    require(ROSTERS["feb"][1] == docs["frame_after29"]["inputs"]["rosters/feb01/roster_verified.json"], "February manifest")
    require(MONTHS["jan"][1] == jan["cfg"]["month"], "January actions")
    require(MONTHS["feb"][1] == docs["missing_feb29"]["previous_event_file_sha256"], "February actions")
    return pre, post, flags, targets, stub, jan


def scope(pre, targets, jan):
    revs = {e["rev"] for e in jan["events"] if e["page_id"] in pre and e["entity"] == "revision"}
    revs.update(p["prior_snapshot"] for p in pre.values() if p["prior_snapshot"])
    names = sorted(r["title"] for r in targets.values())
    ids = sorted(set(pre) | {r["draft_creation_other_id"] for r in pre.values() if r["draft_creation_other_id"]})
    return dict(ids=ids, revs=sorted(revs), names=names, inputs=INPUTS, window=list(WINDOW),
                page_query=digest(PAGE_QUERY.encode()), event_query=digest(EVENT_QUERY.encode()))


def select(c, query, args):
    result = c.execute(query, args)
    cols = [x[0] for x in result.description]
    return [dict(zip(cols, row, strict=True)) for row in result.fetchall()]


def extract():
    pre, _, _, targets, _, jan = inputs()
    config = scope(pre, targets, jan)
    if PARTS.exists():
        with gzip.open(PARTS) as src:
            require(json.load(src)["config"] == config, "scope")
        print(sha(PARTS))
        return
    sys.path.append(str(HERE.parents[1] / "design/research/public_data_audit_20261224/.deps"))
    import duckdb
    data = dict(config=config)
    ids, revs, names = config["ids"], config["revs"], config["names"]
    with duckdb.connect(config={"threads": 1, "memory_limit": "350MB", "temp_directory": "",
                                "preserve_insertion_order": False}) as c:
        c.execute("set enable_progress_bar=false")
        for i, key in enumerate(("jan", "feb")):
            folder, token = ROSTERS[key]
            folder = PRIVATE / folder
            meta = json.loads(bound(folder / "roster_verified.json", token).read_bytes())
            require(meta["complete"] and len(meta["parts"]) == 68, "parts")
            files = [bound(folder / name, h) for name, h in sorted(meta["parts"].items())]
            month, token2 = MONTHS[key]
            monthly = bound(PRIVATE / "events" / (month + ".parquet"), token2)
            paths = [str(p) for p in files]
            files.append(monthly)
            def stats():
                return [(p.stat().st_size, p.stat().st_mtime_ns) for p in files]
            before = stats()
            n = c.execute("select count(*) from read_parquet(?)", [paths]).fetchone()[0]
            require(n == meta["rows"], "row count")
            roster = select(c, PAGE_QUERY, [paths, ids, revs, names])
            events = select(c, EVENT_QUERY, [str(monthly), WINDOW[i], WINDOW[i+1], ids, revs, revs, names])
            require(before == stats(), "source touched")
            data[key] = dict(footer=meta["dump_footer"], rows=n, manifest=token, event_source=token2,
                             parts=len(paths), roster=roster, events=events)
            print(key, n, len(roster), len(events), flush=True)
    write_once(PARTS, gzip.compress(encode(data), mtime=0), True)
    print(sha(PARTS))


def february(t, roster, events, footer=FOOTER):
    """Require a unique reverse lookup and no observed activity in the entire possible interval."""
    pid, rev, title = t["page_id"], t["rev"], t["title"]
    by_page = [r for r in roster if r["page_id"] == pid]
    by_rev = [r for r in roster if r["rev"] == rev]
    by_name = [r for r in roster if r["ns"] == 0 and r["title"] == title]
    reused = [e for e in events if e["entity"] == "revision" and e["rev"] == rev]
    through = [e for e in events if WINDOW[1] <= e["ts"] <= footer and
               (e["page_id"] == pid or e["parent"] == rev or e["rev"] == rev or
                (e["ns"] == 0 and e["title"] == title))]
    # Keep successors after the footer separate. They do not prove the role at opening.
    children = [e for e in events if e["entity"] == "revision" and e["parent"] == rev]
    reasons = []
    if len(by_page) != 1:
        reasons.append("page_absent" if not by_page else "page_ambiguous")
    if len(by_rev) != 1:
        reasons.append("revision_absent" if not by_rev else "revision_ambiguous")
    if by_rev and any(r["page_id"] != pid for r in by_rev):
        reasons.append("revision_other_owner")
    if len(by_name) != 1 or by_name[0]["page_id"] != pid:
        reasons.append("name_absent" if not by_name else "name_other_or_duplicate")
    if reused:
        reasons.append("revision_reappears_in_february_events")
    if through:
        reasons.append("observed_activity_before_or_at_footer")
    if len(by_page) == 1:
        row = by_page[0]
        if row["rev"] != rev:
            reasons.append("different_revision")
        if row["ns"] != 0 or row["title"] != title:
            reasons.append("name_or_space_mismatch")
        if row["is_wikitext"] is not True or row["nbytes"] != t["nbytes"] or row["nbytes"] <= 0:
            reasons.append("model_or_length_mismatch")
        if not isinstance(row["is_redirect"], bool):
            reasons.append("unknown_flag")
    role = None
    if not reasons:
        require(by_page == by_rev == by_name, "nonidentical intersections")
        role = "redirect" if by_page[0]["is_redirect"] else "ordinary"
    return dict(page=by_page, revision_owners=[r["page_id"] for r in by_rev],
                name_owners=[r["page_id"] for r in by_name], later_role_evidence=role,
                feb_repeated_revision_rows=[e["source_row"] for e in reused],
                actions_to_footer=[e["source_row"] for e in through],
                direct_successors=[e["source_row"] for e in children], barriers=reasons)


def trace_chain(t, anchor, events):
    """Follow parents, including checks against foreign owners, forks and time reversal."""
    pid = t["page_id"]
    edits = [e for e in events if e["entity"] == "revision"]
    own = [e for e in edits if e["page_id"] == pid]
    by_rev = unique(own, "rev")
    heads = [e for e in edits if e["rev"] == t["rev"]]
    require(len(heads) == 1 and all(heads[0][x] == t[x] for x in
            ("page_id", "parent", "title", "ts", "nbytes")), "head metadata")
    require(heads[0]["content_hash"] == t["expected_digest"] and t["expected_digest"], "head digest")
    owners = defaultdict(list)
    children = defaultdict(list)
    for e in edits:
        owners[e["rev"]].append(e)
        children[e["parent"]].append(e)
    order, seen = [], set()
    current = t["rev"]
    while current != anchor:
        require(current in by_rev and current not in seen and current, "chain gap or cycle")
        e = by_rev[current]
        require(e["action"] == "create" and WINDOW[0] <= e["ts"] < WINDOW[1], "edit outside scope")
        require(len(owners[current]) == 1, "version owner collision")
        require(children[current] == order[-1:], "successor collision")
        if order:
            require(e["ts"] <= order[-1]["ts"], "time reversal")
        seen.add(current)
        order.append(e)
        current = e["parent"]
    require(order, "no chain to distinct anchor")
    if anchor:
        require(children[anchor] == order[-1:], "branch at anchor")
        require(not owners[anchor] or len(owners[anchor]) == 1 and anchor in by_rev and
                by_rev[anchor]["ts"] <= order[-1]["ts"], "anchor conflict")
    require(not any(e["rev"] != anchor and e["rev"] not in seen and e["ts"] >= order[-1]["ts"]
                    for e in own), "unaccounted edit")
    return list(reversed(order))


PROJECTION_HASH = "bb1805b459feb4f1cc6dc7cbf65bb52357e26b5294e0c231b5fad901a1e273aa"
MOVE_PARTS = HOME / "role_bridge30_moves.json.gz"
MOVE_QUERY = """
select source_row, entity, action, ts::varchar ts, page_id, title, ns, rev
from read_parquet(?)
where ts >= ?::timestamp and ts < ?::timestamp and
  ((entity='revision' and rev in (select unnest(?)::bigint))
   or (entity='page' and action='move' and ts in (select unnest(?)::timestamp)))
order by ts,source_row
"""


def move_scope(pre, jan):
    logs = {v for r in pre.values() for v in r["root_move_logs"]}
    moves = [m for m in jan["logs"] if m["log_id"] in logs]
    require(len(logs) == len(moves) == 22 and all(m["associated"] for m in moves), "root move ids")
    return dict(queries=digest(MOVE_QUERY.encode()), events=MONTHS["jan"][1], inputs=INPUTS,
                assoc=sorted(m["associated"] for m in moves), times=sorted(m["at_utc"] for m in moves))


def extract_moves():
    pre, _, _, _, _, jan = inputs()
    cfg = move_scope(pre, jan)
    if not MOVE_PARTS.exists():
        sys.path.append(str(HERE.parents[1] / "design/research/public_data_audit_20261224/.deps"))
        import duckdb
        file = bound(PRIVATE / "events/2025-01.parquet", cfg["events"])
        before = file.stat()
        with duckdb.connect(config={"threads": 1, "memory_limit": "320MB", "temp_directory": ""}) as c:
            c.execute("set enable_progress_bar=false")
            rows = select(c, MOVE_QUERY, [str(file), *WINDOW[:2], cfg["assoc"], cfg["times"]])
        after = file.stat()
        require((before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size), "modified monthly file")
        payload = dict(config=cfg, rows=rows)
        write_once(MOVE_PARTS, gzip.compress(encode(payload), mtime=0), True)
    with gzip.open(MOVE_PARTS) as f:
        saved = json.load(f)
    require(saved["config"] == cfg, "move scope")
    print(sha(MOVE_PARTS), len(saved["rows"]))


MOVE_HASH = "bb24bad3664fa2c56537aef22b37a50bab963731f82b5e1985ee02ffa7fddd9f"


def full(e):
    prefix = {0: "", 2: "User:", 118: "Draft:"}.get(e["ns"])
    return prefix + e["title"] if prefix is not None and e["title"] else None


def verify_move(log, action, associated):
    """Tie the moved page to its own revision. Do not transfer it to the new page at the old name."""
    from datetime import datetime
    require(log["kind"] == "move" and log["op"] in ("move", "move_redir") and
            log["src"] and log["dst"] and log["src"] != log["dst"], "missing move endpoints")
    require(action["entity"] == "page" and action["action"] == "move" and action["ts"] == log["at_utc"]
            and full(action) == log["dst"], "wrong move action")
    require(associated["entity"] == "revision" and associated["action"] == "create" and
            associated["page_id"] == action["page_id"] and associated["rev"] == log["associated"], "move ownership")
    lag = (datetime.fromisoformat(action["ts"]) - datetime.fromisoformat(associated["ts"])).total_seconds()
    require((lag == 0 and full(associated) == log["dst"]) or
            (lag == 1 and full(associated) == log["src"]), "unverified move order")
    return dict(log_id=log["log_id"], move_row=action["source_row"], associated_row=associated["source_row"],
                moved_page=action["page_id"], revision=associated["rev"], lag_seconds=int(lag))


def move_at_birth(first, logs, pairs, roster):
    match = [l for l in logs if l["kind"] == "move" and l["at_utc"] == first["ts"] and
             l["src"] == full(first) and l["dst"] and l["no_redirect"] == 0]
    require(len(match) == 1, "move source is ambiguous")
    log = match[0]
    action, = [e for e in pairs if e["entity"] == "page" and e["action"] == "move"
               and e["ts"] == first["ts"] and full(e) == log["dst"]]
    associated, = [e for e in pairs if e["rev"] == log["associated"] and e["entity"] == "revision"]
    link = verify_move(log, action, associated)
    require(link["moved_page"] != first["page_id"] and link["revision"] != first["rev"], "same owner")
    owners = [r["page_id"] for r in roster if r["ns"] == 0 and r["title"] == log["src"]]
    require(not owners or owners == [link["moved_page"]], "different January owner")
    return dict(**link, older_owner_in_roster=bool(owners))


def verify_route(t, actions, chain, logs):
    first, end = chain[0], chain[-1]
    current = full(first)
    require(current, "unknown starting name")
    sequence = []
    refs = []
    for m in actions:
        if m["action"] != "move":
            continue
        link, = [l for l in logs if l["kind"] == "move" and l["at_utc"] == m["ts"]
                 and l["src"] == current and l["dst"] == full(m)]
        related, = [e for e in chain if e["rev"] == link["associated"]]
        refs.append(verify_move(link, m, related))
        current = link["dst"]
        sequence.append((m["ts"], current))
    require(current == t["title"] and (not sequence or sequence[-1][0] < WINDOW[1]), "final title")
    for e in chain:
        expected = [dest for stamp, dest in sequence if stamp <= e["ts"]]
        require((expected[-1] if expected else full(first)) == full(e), "inconsistent revision name")
    if end["ns"] != 0:
        require(sequence and sequence[-1][0] > end["ts"] and refs[-1]["revision"] == end["rev"],
                "last move not linked")
    return refs


def january(t, prior, stub, roster, events, logs, pairs):
    k = t["page_id"]
    page = [x for x in roster if x["page_id"] == k]
    require(len(page) <= 1 and not any(e["rev"] == t["rev"] for e in roster), "January roster ambiguity")
    anchor = page[0]["rev"] if page else 0
    seq = trace_chain(t, anchor, events)
    first = seq[0]
    prior_anchor = prior["prior_snapshot"]
    if prior_anchor:
        require(prior_anchor in [anchor] + [e["rev"] for e in seq], "missing old anchor")
        suffix = [anchor] + [e["rev"] for e in seq]
        after = suffix[suffix.index(prior_anchor) + 1:]
    else:
        require(not page, "unexpected anchor")
        after = [e["rev"] for e in seq]
    require(len(after) == prior["edits_checked"] and after[0] == prior["root_or_first_child"]
            and seq[-1]["source_row"] == prior["head_row"], "prior chain disagreement")
    if page:
        janrow = page[0]
        require(janrow["ns"] == first["ns"] and (first["ns"] != 0 or janrow["title"] == first["title"]),
                "January namespace or title")
        if prior_anchor == anchor:
            comparison = "prior_anchor_matches_roster"
        else:
            comparison = "older_roster_revision_on_path"
    else:
        comparison = "root_with_later_january_stub" if prior_anchor else "root_after_january_roster"
        require(first["ts"] > "2025-01-23 13:51:21", "first edit before January footer")
    if stub["jan_rev"]:
        require(int(stub["jan_rev"]) == prior_anchor and stub["jan_ts"] < t["ts"], "stub revision")
        event = [e for e in events if e["rev"] == prior_anchor and e["entity"] == "revision"]
        if event:
            e, = event
            require((e["page_id"], e["ts"], e["nbytes"], e["parent"]) ==
                    (k, stub["jan_ts"], int(stub["jan_bytes"]), int(stub["jan_parent"] or 0)), "stub evidence")
        if anchor == prior_anchor:
            require(janrow["ns"] == 0 and janrow["nbytes"] == int(stub["jan_bytes"]) and
                    janrow["is_redirect"] == (stub["jan_redirect"] == "True") and
                    janrow["is_wikitext"] == (stub["jan_wiki"] == "True"), "stub differs from same-version row")
    own = [e for e in events if e["page_id"] == k and e["entity"] == "page"
           and e["ts"] >= min(first["ts"], "2025-01-23 13:51:21")]
    require(all(e["action"] == "move" or not page and e["action"] in ("create", "create-page")
                and e["ts"] == first["ts"] and full(e) == full(first) for e in own), "unexplained page event")
    require(not any(e["page_id"] != k and e["ns"] == 0 and e["title"] == t["title"]
                    and e["ts"] >= t["ts"] for e in events), "competing owner near opening")
    moves = verify_route(t, own, seq, logs)
    birth, moved, clock = "older_roster", None, "not_checked_before_anchor"
    if not page:
        ops = Counter(e["action"] for e in own if e["action"] != "move")
        clock = ("missing" if first["created"] is None else
                 "matches_root" if first["created"] == first["ts"] else "differs_from_root")
        if ops["create-page"] == 1:
            birth = "matching_create_page"
        else:
            require(ops == {"create": 1}, "unknown birth")
            competing = [e for e in events if e["entity"] == "page" and e["action"] == "create-page"
                         and e["page_id"] != k and e["title"] == first["title"]
                         and e["ts"] == first["ts"] and e["ns"] == 118]
            if competing:
                require([e["page_id"] for e in competing] == [prior["draft_creation_other_id"]], "draft conflict")
                birth = "competing_draft"
            elif prior["root_move_logs"]:
                moved = move_at_birth(first, logs, pairs, roster)
                require([moved["log_id"]] == prior["root_move_logs"], "source log")
                birth = "verified_distinct_page_move"
            else:
                birth = "uncorroborated_creation"
    return dict(roster=page, chain_start=anchor, prior_anchor=prior_anchor, anchor_comparison=comparison,
                stub_time=stub["jan_ts"] or None, first_time=first["ts"], last_time=seq[-1]["ts"],
                chain_rows=[e["source_row"] for e in seq], action_rows=[e["source_row"] for e in own],
                own_moves=moves, birth=birth, move_at_birth=moved, root_created_field=clock,
                identity_support=birth not in ("competing_draft", "uncorroborated_creation"))


def changed_revision(t, row, events):
    """A later equal checksum is a separate clue, never the requested revision."""
    if not row or row["rev"] == t["rev"]:
        return None
    edits = [e for e in events if e["entity"] == "revision"]
    current, chain, seen = row["rev"], [], set()
    while current != t["rev"]:
        require(current and current not in seen, "later chain gap or cycle")
        seen.add(current)
        e, = [e for e in edits if e["rev"] == current]
        require(e["action"] == "create" and e["page_id"] == t["page_id"] and
                WINDOW[1] <= e["ts"] <= FOOTER and (not chain or e["ts"] <= chain[-1]["ts"]),
                "later chain time or owner")
        chain.append(e)
        current = e["parent"]
    end = chain[0]
    require(all(end[x] == row[x] for x in ("page_id", "ns", "title", "nbytes", "rev")), "later roster metadata")
    equal = (row["ns"] == 0 and row["title"] == t["title"] and row["nbytes"] == t["nbytes"]
             and row["is_wikitext"] is True and bool(t["expected_digest"]) and
             end["content_hash"] == t["expected_digest"])
    return dict(roster_revision=row["rev"], matching_metadata_and_hash=equal,
                roster_flag=row["is_redirect"], roster_revision_time=end["ts"],
                path=[dict(source_row=e["source_row"], rev=e["rev"], ts=e["ts"], nbytes=e["nbytes"])
                      for e in reversed(chain)], counts_as_same_revision=False)


def classify(jan, feb, changed, flags):
    issues = ["same_revision_body_unavailable"]
    if jan["root_created_field"] in ("missing", "differs_from_root"):
        issues.append("created_field_" + jan["root_created_field"])
    if not jan["identity_support"]:
        issues.append(jan["birth"])
    issues.extend(feb["barriers"])
    if changed and changed["matching_metadata_and_hash"]:
        issues.append("same_digest_different_revision")
    if flags["delete_log_id"] and not feb["later_role_evidence"]:
        issues.append("later_deletion_hint_only")
    role = feb["later_role_evidence"] if jan["identity_support"] else None
    if role is not None:
        status = "identity_and_role_evidence"
        use = "retrospective_identity_and_role_audit"
    elif jan["identity_support"]:
        status = "identity_evidence_only"
        use = "retrospective_identity_audit_no_role"
    else:
        status = "identity_unsettled"
        use = "investigate_identity_only"
    return dict(status=status, role=role, barriers_or_cautions=issues, permitted_evidence_use=use,
                body_verified=False, approved_for_sampling=False, eligible_for_body_tasks=False)


def audit():
    pre, post, flags, targets, stub, jan = inputs()
    data = json_gz(PARTS, PROJECTION_HASH)
    pair_data = json_gz(MOVE_PARTS, MOVE_HASH)
    require(data["config"] == scope(pre, targets, jan) and pair_data["config"] == move_scope(pre, jan), "scope")
    for name in ("jan", "feb"):
        roster = data[name]
        require(roster["manifest"] == ROSTERS[name][1] and roster["event_source"] == MONTHS[name][1], "source")
        meta = json.loads(bound(PRIVATE / ROSTERS[name][0] / "roster_verified.json", roster["manifest"]).read_bytes())
        require(meta["complete"] and meta["rows"] == roster["rows"] and len(meta["parts"]) == roster["parts"]
                and meta["dump_footer"] == roster["footer"], "roster receipt")
        require(all(e["part"] in meta["parts"] and e["row_no"] >= 0 for e in roster["roster"]), "row pointers")
        unique(roster["events"], "source_row")
    require(data["jan"]["footer"].endswith("2025-01-23 13:51:21")
            and data["feb"]["footer"].endswith("2025-02-01  9:31:21"), "footer")
    j, f = data["jan"], data["feb"]
    require([e for e in j["events"] if e["page_id"] in pre] ==
            [e for e in jan["events"] if e["page_id"] in pre], "January scope mismatch")
    rows = []
    for k, t in sorted(targets.items()):
        early = january(t, pre[k], stub[k], j["roster"], j["events"], jan["logs"], pair_data["rows"])
        late = february(t, f["roster"], f["events"])
        row = late["page"][0] if len(late["page"]) == 1 else None
        changed = changed_revision(t, row, f["events"])
        decision = classify(early, late, changed, flags[k])
        # Compare a fixed earlier diagnostic after deriving the evidence independently.
        require(flags[k]["same_revision_ordinary"] == (late["later_role_evidence"] == "ordinary")
                and flags[k]["same_revision_redirect"] == (late["later_role_evidence"] == "redirect"),
                "cross-check with prior diagnostics")
        deletion = post[k]["delete_steps"]
        later_delete = dict(ts=deletion[0]["event"]["ts"], source_row=deletion[0]["event"]["source_row"],
                             redirect_log=flags[k]["delete_log_id"]) if deletion else None
        rows.append(dict(page_id=k, rev=t["rev"], opening_exclusive=WINDOW[1], january=early,
                         february=late, later_version=changed, later_deletion=later_delete, **decision))
    return rows, data


def summary(rows, data, details_hash):
    linked = [r for r in rows if r["status"] == "identity_and_role_evidence"]
    moves = [r["january"]["move_at_birth"] for r in rows if r["january"]["move_at_birth"]]
    groups = sorted({r["status"] for r in rows})
    return dict(inputs=INPUTS, sources_sha256=PROJECTION_HASH, moves_sha256=MOVE_HASH,
        sources_file=PARTS.name, moves_file=MOVE_PARTS.name, details_file=DETAIL.name,
        script=sha(Path(__file__)), details_sha256=details_hash, pages=len(rows), cutoff_exclusive=WINDOW[1],
        coverage={d:{key:data[d][key] for key in ("manifest", "event_source", "rows", "parts", "footer")}
                  for d in ("jan", "feb")},
        status=Counter(r["status"] for r in rows), role=Counter(r["role"] for r in linked),
        birth=Counter(r["january"]["birth"] for r in rows),
        anchors=Counter(r["january"]["anchor_comparison"] for r in rows),
        birth_by_status={n:Counter(r["january"]["birth"] for r in rows if r["status"] == n) for n in groups},
        created_field_by_status={n:Counter(r["january"]["root_created_field"] for r in rows if r["status"] == n)
                                 for n in groups},
        move_at_birth=dict(pages=len(moves), distinct_page_links=sum(bool(m["moved_page"]) for m in moves),
            same_owner_in_january_roster=sum(m["older_owner_in_roster"] for m in moves),
            lag_seconds=Counter(str(m["lag_seconds"]) for m in moves)),
        january_chain_events=sum(len(r["january"]["chain_rows"]) for r in rows),
        linked_moves_of_subject=sum(len(r["january"]["own_moves"]) for r in rows),
        later_deletion_observed=sum(bool(r["later_deletion"]) for r in rows),
        unresolved_identity_ids=[r["page_id"] for r in rows if r["status"] == "identity_unsettled"],
        missing_roster_id=sum(not r["february"]["page"] for r in rows),
        different_revision=sum(bool(r["later_version"]) for r in rows),
        same_digest_different_revision_ids=[r["page_id"] for r in rows if r["later_version"] and
                                            r["later_version"]["matching_metadata_and_hash"]],
        later_deletion_hint_only_ids=[r["page_id"] for r in rows if "later_deletion_hint_only" in r["barriers_or_cautions"]],
        post_revision_reappeared=sum(bool(r["february"]["feb_repeated_revision_rows"]) for r in rows),
        conflicting_owners=[r["page_id"] for r in rows if "revision_other_owner" in r["barriers_or_cautions"]],
        same_version_role_with_activity_through_footer=sum(bool(r["february"]["actions_to_footer"]) for r in linked),
        same_version_role_with_created_clock_caution=sum(r["january"]["root_created_field"] in ("missing", "differs_from_root")
                                                  for r in linked),
        overlapping_cautions=Counter(i for r in rows for i in r["barriers_or_cautions"]),
        used_for_selection=False, draw_allowed=False, eligibility_changed=False, body_verified=0, integrated=False,
        limits=[
            "No sampling decision or opening-body verification. The 132 pages retain their original status.",
            "Role support is retrospective metadata evidence, not a new input to selection, popularity, or business queries.",
            "The decoded page tables have revision IDs but no timestamp for individual reads. Their footers bound diagnostics only.",
            "Same-version roles require a unique page, title and revision owner, main namespace, matching length and model, "
            "a supported January path and no scoped event through the February footer. Unseen events remain possible.",
            "The January table and article stubs may reflect different revisions within a dump cycle. Chains cover the "
            "anchor to the opening head only. Matching create-page actions do not resolve all birth dates.",
            "The created field may be missing or earlier than a directly observed creation. It is not used to impute a birth date.",
            "The February table is not evidence of a redirect destination or of text availability. A later version, even "
            "with the same digest, does not enter the exact-version count. A different owner is never substituted.",
            "Roster sources retain zero-based parquet row numbers. Monthly actions retain their original source_row values.",
        ])


def run(save):
    rows, data = audit()
    payload = gzip.compress(b"".join(map(encode, rows)), mtime=0)
    result = summary(rows, data, digest(payload))
    write_once(DETAIL, payload, save)
    write_once(OUT, encode(result), save)
    print(sha(OUT), sha(DETAIL), result["status"], result["role"])


if __name__ == "__main__":
    if sys.argv[1:] == ["--extract"]:
        extract()
        extract_moves()
    elif sys.argv[1:] in (["--save"], ["--check"]):
        run(sys.argv[1:] == ["--save"])
    else:
        raise ValueError("expected --extract, --save or --check")
