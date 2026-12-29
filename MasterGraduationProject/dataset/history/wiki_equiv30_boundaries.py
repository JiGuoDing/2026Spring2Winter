"""Rebuild the visible event prefixes and exercise real SQL at cutoffs."""
from bisect import bisect_right
from contextlib import closing
from datetime import datetime, timedelta
import gzip
import json
from hashlib import file_digest, sha256

import wiki_equiv30 as w
from wiki_equiv30 import ROOT, ENV, digest, require
from expanded.wiki import Backend, _digest, duckdb
from expanded.scopes import wiki_groups

WIKI = ROOT / "private/unified_wiki"
SUM = "b401b2c00887bbf8743fa441327e69f411135f42d3ddf1659bc746138b67a623"
SOURCES = {
    "all": "bizsource420/pages.parquet",
    "extension": "objects_pages.parquet",
    "universe": "results/chain_sources/universe_pages.parquet",
    "cohort": "results/scale_sources/universe_pages.parquet",
}


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def path_for(name):
    if name.startswith("objects_"):
        return ROOT / "results/live_sources" / name
    return (ROOT if name.startswith("results/") else WIKI) / name


def signed_inputs():
    summary = w.checked("results/grow29/summary.json", SUM)
    stamp = json.loads((ROOT / "private/grow29/verified.json").read_bytes())
    require(stamp["summary_sha256"] == SUM, "verification stamp")
    for file, expected in summary["files"].items():
        require(sha(ROOT / "results/grow29" / file) == expected, f"changed replay file {file}")
    for name in ("expanded/wiki.py", "expanded/scopes.py", "live/backend.py", "live/graph.py",
                 "live/daily.py", "rolling_inputs/adapter.py", "chain/wiki.py", "scale/wiki.py",
                 "live/roster.py", "chain/roster.py", "scale/roster.py", "business/catalog/contract.py"):
        require(sha(ROOT / name) == ENV["files"][name], "backend drift " + name)
    for name in ("continuation/wiki/__init__.py", "continuation/wiki/growth_rollforward.sql"):
        require(sha(ROOT / name) == summary["inputs"][name], "continuation drift " + name)
    for name, expected in ENV["source_hashes"].items():
        if name == "executed_size_sql":
            from live.daily import runtime_query
            require(sha256(runtime_query(w.SIZE).encode()).hexdigest() == expected, "NULL size branch")
        else:
            require(sha(path_for(name)) == expected, "source drift " + name)
    return summary


def wire(t):
    return t.isoformat()+"Z"


class Clock:
    """Only timestamps at or before as_of are counted. No row digest participates."""
    def __init__(self):
        with duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "128MB"}) as db:
            def read(sql, name):
                return db.execute(sql+" from read_parquet(?)", [str(path_for(name))]).fetchall()

            groups = wiki_groups(WIKI)
            for scope, name in SOURCES.items():
                groups[scope] = [x[0] for x in read("select page_id", name)]
            for scope, ids in groups.items():
                require(len(set(ids)) == len(ids), "not a unique group")
            self.scopes = {s: (len(ids), _digest(sorted(ids))) for s, ids in groups.items()}
            self.events = sorted(read("select ts, page_id, rev", "febversions540/versions.parquet"))
            edits = read("select ts, page_id, rev", "febdays540/edits.parquet")
            recent = [e for e in edits if e[0] >= datetime(2025, 2, 1)]
            require(set(recent) <= set(self.events) and len(recent) == len(set(recent)), "untracked live edit")
            require(len(self.events) == 1233 and all(datetime(2025, 2, 1) <= e[0] < datetime(2025, 3, 1)
                                                    for e in self.events), "unexpected revision timeline")
            self.edits = len(recent)
            self.times = {}
            for g in groups.keys() - {"extension", "universe", "cohort"}:
                members = set(groups[g])
                self.times[g] = [t for t, p, _ in self.events if p in members]
            require(len(self.times["all"]) == len(self.events), "revision outside roster")
            traffic = ["febdays540/traffic.parquet", "results/live_sources/daily_cells.parquet",
                       "objects_traffic.parquet", "results/chain_sources/universe_traffic.parquet",
                       "results/scale_sources/universe_traffic.parquet"]
            self.releases = {}
            for name in traffic:
                rows, bad = read("select count(*),count(*) filter (where day_utc is null or "
                                 "ready is distinct from day_utc + interval '2 days')", name)[0]
                require(rows and not bad, "not a UTC D+2 release " + name)
                self.releases[name] = rows
        ledger = json.loads(gzip.decompress(path_for("results/live_sources/tokens.json.gz").read_bytes()))
        require(sorted((datetime.fromisoformat(t[:19]), p, rev) for p, rev, t, *_ in ledger["versions"])
                == self.events, "graph event coverage")
        for t in w.LIVE:
            if "edits" in w.ENTRIES[t]["dependencies"]:
                require("ts < $stop::DATE" in w.SQL[t], "unbounded arrival edits")

    def report(self):
        return dict(scopes={s: dict(pages=v[0], sha256=v[1], revisions=len(self.times[s]) if s in self.times else None)
                            for s, v in sorted(self.scopes.items())}, releases_checked=self.releases,
                    february_edits_matching_revision_events=self.edits, revision_events=len(self.events),
                    graph_ledger_events=len(self.events), distinct_revision_times=len(set(self.times["all"])))

    def bind(self, r, s):
        scope = s["scope"]
        require(self.scopes[scope] == (s["scope_size"], s["scope_sha256"]), "wrong opening membership")
        when = datetime.fromisoformat(r["at"][:-1])
        if r["action"] == "scheduled_review" and s["tool"] == "growth_top":
            when = datetime.combine(when.date()-w.DAY, datetime.min.time())
        raw = s.get("input_snapshot", "")
        if "/revision-events-" in raw:
            require(int(raw.rsplit("-", 1)[1]) == bisect_right(self.times["all"], when), "wrong global prefix")
        if s["tool"] in w.LIVE:
            n = bisect_right(self.times[scope], when)
            if s["tool"] in w.GRAPH:
                require(n == s["group_revision_count"], "graph group assertion")
            return n
        return None


def group_key(r, s, group_prefix):
    """Optional tighter equivalence. Keep date even for sources-only tools."""
    if s["tool"] not in w.LIVE:
        return w.key(r, s)
    require(type(group_prefix) is int and group_prefix >= 0, "missing group prefix")
    base = w.key(r, s, "unsafe")
    if base is None:
        return None
    return digest([base.hex(), s["as_of"][:10], "scope_revision_prefix", group_prefix])


def probes(clock):
    """Synthetic arrival times, actual business SQL over signed historical inputs."""
    results = {}
    second = timedelta(seconds=1)
    # This real revision changed explicit citations from 15 to 16 on page 57322701.
    event = datetime(2025, 2, 1, 0, 36, 2)
    require(any(p == 57322701 and t == event for t, p, _ in clock.events), "citation event missing")
    with closing(Backend(root=WIKI)) as engine:
        for label, tool, scope, params, moment, offsets, expected in (
                ("inside_scope", "ref_distribution", "all", {"threshold":16}, event, (-1,0,1), (False,True)),
                ("outside_scope", "ref_distribution", "screen", {"threshold":16}, event, (-1,0), (True,)),
                ("midnight", "growth_top", "all", {"width_days":3, "k":10},
                 datetime(2025,2,2), (-1,0,1), (False,True))):
            rows = []
            for n in offsets:
                t = moment + n*second
                r = dict(scope="wiki", tenant="alpha", at=wire(t), object=scope, action="independent", params=params)
                # Reproduce live.backend.Backend's exact labels on the expanded
                # engine, avoiding initialization of unrelated domain engines.
                s = engine.execute(tool, params, r["at"], "alpha", scope)
                s.update(tool=tool, input_snapshot=s["snapshot"])
                s["snapshot"] = (f"arrival/{scope}/{t.date()}/{bisect_right(engine.change_times,t)}"
                                 if tool in w.LIVE else f"daily/{scope}/{t.date()}")
                s["bindings"] = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k,v in s["bindings"].items()}
                group = clock.bind(r, s)
                keys = {mode:w.key(r,s,mode).hex() for mode in ("strict","dependency","unsafe")}
                keys["group"] = group_key(r,s,group).hex()
                require(s["verified"] and s["reference_sha256"] == _digest(s["rows"]), "boundary check")
                rows.append(dict(at=r["at"], as_of=s["as_of"], input_snapshot=s["input_snapshot"],
                                 snapshot=s["snapshot"], bindings=s["bindings"], group_revision_count=group,
                                 keys=keys, ordered_output=s["reference_sha256"],
                                 bands=s["rows"] if tool == "ref_distribution" else None))
            comparisons = []
            for a,b,same in zip(rows[:-1],rows[1:],expected,strict=True):
                equal = {k:a["keys"][k] == b["keys"][k] for k in a["keys"]}
                require((a["ordered_output"] == b["ordered_output"]) == same and equal["group"] == same
                        and equal["dependency"] == (same and label != "outside_scope"), "boundary disagreement")
                comparisons.append(dict(same_output=same, same_key=equal))
            results[label] = dict(tool=tool, scope=scope, probes=rows, adjacent=comparisons)
    return results
