"""Pre-execution Wiki SQL identity for the frozen February 2025 replay.

The caller binds scope/ACL, clocks and visible source versions *before* lookup.
This module does not verify the origin of an arbitrary receipt. Run the companion
audit against the source timeline and SQL manifests before trusting a new batch.
Row values are used only as normal arguments once a parent has actually run.
The identity is for one SQL result, not a rendered report or its delivery clock.
"""
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DAY = timedelta(days=1)
CATALOG = "51d9befb009d7d6703c254f171c1265d2e86a020ebdb96daaeb4a08ec52bcac0"
POLICY = "eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89"
ENVIRONMENT = "8d1567873362ddff95b1a2c5f14fc6f2b3699edfc6316e6d29b8c53c957d513b"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).digest()


def checked(rel, expected):
    blob = (ROOT / rel).read_bytes()
    require(sha256(blob).hexdigest() == expected, f"changed input {rel}")
    return json.loads(blob)


ENV = checked("results/grow29/environment.json", ENVIRONMENT)["gpu04"]
# Namespace the *entire* immutable replay installation. This constant is never
# used to distinguish requests or to decide whether a future update will matter.
SOURCE = digest(["wiki-daily-or-arrival-v1", ENV["source_hashes"]]).hex()
GRANTS = {owner: (lo.replace(" ", "T")+"Z", hi.replace(" ", "T")+"Z")
          for owner, domain, lo, hi in checked("results/filing_business_v1.json", POLICY)["report"]["rules"]
          if domain == "wiki"}
ENTRIES = {k: v for k, v in checked("business/catalog/catalog.json", CATALOG)["entries"].items()
           if v["scope"] == "wiki"}
LIVE = {t for t, e in ENTRIES.items() if {"tokens", "sources"}.intersection(e["dependencies"])}
PAIRS = {t for t, e in ENTRIES.items() if "pairs" in e["dependencies"]}
GRAPH = {t for t, e in ENTRIES.items() if "tokens" in e["dependencies"]}
SIZE = "extended/ref_per_size"
VARIANTS = {SIZE} | {t for t, e in ENTRIES.items() if {"cells", "edit_size"}.intersection(e["dependencies"])}
ROLL = "wiki_growth_rollforward"
LINKS = {"pages_cluster_neighbors": "rolling/edit_clusters", "pages_leader_review": "repeat_leaders",
         "pages_edit_followup": "rolling/edit_neighbors", "pages_gap_evidence": "extended/unmatched_runs"}
FOLLOW = {t: "growth_top" for t in ("wiki_contribution", "wiki_edits", "wiki_calendar", "wiki_streak",
                                    "wiki_edit_overlap", ROLL)} | LINKS
SQL_PATH = {k: "business/"+v["sql_file"] for k, v in ENTRIES.items()}
SQL_PATH.update({k: f"{sub}/sql/{k}.sql" for sub, tools in (
    ("chain", ("wiki_contribution", "wiki_edits", "wiki_calendar")),
    ("scale", ("wiki_edit_overlap", "wiki_streak")),
    ("affinity", ("pages_edit_followup", "pages_gap_evidence")),
    ("continuity", ("pages_cluster_neighbors", "pages_leader_review"))) for k in tools})
SQL_PATH[ROLL] = "continuation/wiki/growth_rollforward.sql"
SQL = {t: (ROOT / p).read_text("utf8") for t, p in SQL_PATH.items()}
HASH = {t: sha256(q.encode()).hexdigest() for t, q in SQL.items()}
INPUTS = {t: frozenset(re.findall(r"\$([A-Za-z_][A-Za-z_0-9]*)", q)) for t, q in SQL.items()}
for _t, _v in ENTRIES.items():
    require(INPUTS[_t] == set(_v["inputs"]) and HASH[_t] == _v["sql_sha256"], f"contract drift {_t}")
for _t, _h in ENV["sql_hashes"].items():
    require(HASH[_t] == _h, f"runtime SQL drift {_t}")
require(HASH[ROLL] == "f5f5b3a7238f5f97b4d51a5f2a80531a9877565fe9d3e5a6e2ec4276aa253b9d", "rollforward drift")
for _name, _pin in (("continuity_pages", "164ea592e61cf6b3add2497416f7c3434f625aa753e4d13faee720f7e8004b92"),
                    ("affinity_pages", "f1aa4201926a3064b76aef049c2a4c14f6bbc39f26c3097380e178c1eea3f98a")):
    for _parent, _entry in checked(f"results/{_name}/report.json", _pin)["contracts"].items():
        require(HASH[_entry["detail"]] == _entry["detail_sha256"] and LINKS[_entry["detail"]] == _parent,
                "linked tool drift")


def _clock(wire):
    require(isinstance(wire, str) and len(wire) == 20 and wire[10] == "T" and wire[-1] == "Z"
            and datetime.fromisoformat(wire[:-1]).isoformat() == wire[:-1], "invalid UTC clock")
    return wire


def _versions(r, s, tool, day):
    obj = r["object"]
    prev = (date.fromisoformat(day) - DAY).isoformat()
    reference = prev if r.get("action") == "scheduled_review" and tool == "growth_top" else day
    clock = r["at"] if tool in LIVE else reference+"T00:00:00Z"
    require(s["as_of"] == clock, "wrong visible time")
    label = s.get("input_snapshot")
    if tool == ROLL or tool in LINKS:
        family = "rollforward" if tool == ROLL else "linked"
        source_date = prev if tool == ROLL else day
        require(s.get("source_snapshot") == f"daily/{obj}/{source_date}" and label is None,
                "missing or conflicting parent snapshot")
    else:
        require(not s.get("source_snapshot"), "unexpected parent snapshot")
        if obj in ("extension", "universe", "cohort"):
            require(tool not in LIVE | PAIRS | VARIANTS, "no wide live data")
            family = f"wiki-{obj}-v1"
        elif tool in PAIRS:
            family = "wiki-pairs"
        else:
            family = "wiki-live" if tool in GRAPH else "wiki-p325-v2"
        base = family + "/" + reference
        if family in ("wiki-live", "wiki-p325-v2"):
            match = re.fullmatch(base+r"/revision-events-(0|[1-9][0-9]*)", label or "")
            require(match is not None, "unexpected input version")
            count = match.group(1)
        else:
            require(label == base, "wrong dated source")
    version = f"arrival/{obj}/{reference}/{count}" if tool in LIVE else f"daily/{obj}/{reference}"
    require(s["snapshot"] == version, "wrong data snapshot")
    return family, reference


def _check_arguments(r, s, tool, reference):
    args = s["bindings"]
    require(isinstance(args, dict) and args.keys() == INPUTS[tool], "missing/extra SQL arguments")
    if "start" in args:
        width = r["params"]["width_days"]
        require(type(width) is int and width in (3, 7), "unexpected window")
        stop = date.fromisoformat(reference) - DAY
        expected = dict(stop=stop.isoformat(), start=(stop-2*width*DAY).isoformat())
        if "split" in args:
            expected["split"] = (stop-width*DAY).isoformat()
        require(expected.items() <= args.items(), "window does not match the visible release")
    if tool in FOLLOW:
        pages = args["page_ids"]
        require(isinstance(pages, list) and pages and all(type(i) is int and i > 0 for i in pages),
                "ordered parent arguments required")
        for name in {"old_deltas", "edit_days", "first_times", "last_times", "beginnings", "lengths"} & args.keys():
            require(isinstance(args[name], list) and len(args[name]) == len(pages), "misaligned parent arguments")


def key(r, s, mode="dependency"):
    """Return a bytes key for a bound Wiki step. None means no active grant.

    strict retains both observed versions and the tool clock. dependency
    retains the effective dated SQL view and (for live tools) revision prefix.
    unsafe is a negative control only. All three keep every bound argument.
    """
    require(mode in ("strict", "dependency", "unsafe"), "unknown version rule")
    require(r["scope"] == "wiki", "not Wikimedia")
    at = _clock(r["at"])
    owner = r["tenant"]
    grant = GRANTS.get(owner)
    if not grant or not grant[0] <= at < grant[1]:
        return None
    require("2025-02-01" <= at[:10] < "2025-03-01", "outside audited February")
    tool = s["tool"]
    if tool not in SQL:
        raise NotImplementedError(tool)
    require(s.get("origin_tenant", owner) == owner, "wrong owner")
    require(s.get("source_tool") == FOLLOW.get(tool), "wrong parent")
    require(s["scope"] == r["object"] and type(s["scope_size"]) is int and s["scope_size"] > 0
            and re.fullmatch("[a-f0-9]{64}", s["scope_sha256"]), "missing scope binding")
    require(s["sql_sha256"] == HASH[tool], "SQL drift")
    variant = ("explicit_unknown_length" if tool == SIZE else "original") if tool in VARIANTS else None
    executed = (ENV["source_hashes"]["executed_size_sql"] if tool == SIZE else HASH[tool]) if variant else None
    require(s.get("sql_variant") == variant and s.get("executed_sql_sha256") == executed, "runtime drift")
    family, reference = _versions(r, s, tool, at[:10])
    if not grant[0] <= s["as_of"] < grant[1]:
        return None
    if tool == ROLL and not grant[0] <= s["source_snapshot"][-10:]+"T00:00:00Z" < grant[1]:
        return None
    _check_arguments(r, s, tool, reference)
    base = [SOURCE, owner, grant, tool, HASH[tool], executed, variant, family, s["scope"], s["scope_size"],
            s["scope_sha256"], s.get("source_tool"), s["bindings"]]
    if mode != "unsafe":
        base.extend([s["snapshot"], s.get("source_snapshot")])
    if mode == "strict":
        base.extend([s["as_of"], s.get("input_snapshot")])
    return digest(base)
