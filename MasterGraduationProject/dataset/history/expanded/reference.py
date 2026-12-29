"""Independent, ordered Wikimedia answers. DuckDB only decodes the input rows.

The executor verifies the file receipts and authorizes each call. This module
uses a separate connection, never reads executor views or results, and only
memoizes reference calculations outside the measured SQL execution.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import cached_property, lru_cache
from pathlib import Path
import sys

HISTORY = Path(__file__).resolve().parents[1]
if str(HISTORY) not in sys.path:
    sys.path.insert(0, str(HISTORY))
try:
    import duckdb
except ModuleNotFoundError:
    sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
    import duckdb

from business.reference import independent
from business.extended.reference import reduce_facts
from business.audience.reference import audience_answers
from business.relations.reference import relation_answers
from business.revisions.reference import answers as revision_answers
from business.rolling.reference import rolling_reference


DAY = timedelta(days=1)
OPEN = date(2025, 2, 1)
BASE_FIXED = {"category_counts", "shared_links"}
MORE_FIXED = {"byte_changes", "ref_per_size", "category_uncited", "singleton_categories",
              "category_overlap", "link_prefix", "unmatched_runs", "daily_coverage", "edited_missing"}
RELATIONS = {"edge_reach", "reciprocal_links", "two_hop_gap", "category_exclusive", "topic_visits",
             "topic_edit_concentration", "shared_targets", "leader_link_evidence"}
AUDIENCE_FIXED = {"fragile_categories", "leader_peers", "leader_sources"}
VERSIONS = {"revision_changes", "citation_changes"}
REVISIONS = {"direction_matrix", "citation_transitions", "linked_reversals", "longest_revision_gap",
             "length_boundary", "byte_turnover", "attention_on_change", "followup_day"}
OPENING_ONLY = BASE_FIXED | MORE_FIXED | RELATIONS | AUDIENCE_FIXED | VERSIONS | REVISIONS
CURRENT = {"ref_distribution", "long_uncited", "rank_then_check", "check_then_rank", "attention_by_refs"}
AUDIENCE_DAILY = {"half_reach", "share_gains", "leader_edit_lag", "leader_impact", "leader_sensitivity"}
ROLLING = {"rank_turnover", "paired_rises", "coverage_flow", "growth_streak",
           "edit_clusters", "edit_neighbors", "peak_overlap"}


def _differences(rows, start, stop, size):
    """The two original per-page reducers from node_bizpairs, including missing pairs."""
    grouped = defaultdict(list)
    for page, _, ts, _, _, old, new, before, after in rows:
        if start <= ts.date() < stop:
            left, right = (old, new) if size else (before, after)
            grouped[page].append(None if None in (left, right) else right - left)
    result = []
    for page, seq in sorted(grouped.items()):
        valid = [d for d in seq if d is not None]
        missing = len(seq) - len(valid)
        if size:
            tail = (missing, sum(max(d, 0) for d in valid) if valid else None)
        else:
            tail = (sum(d > 0 for d in valid), sum(d < 0 for d in valid), valid.count(0), missing)
        result.append((page, len(seq), len(valid), *tail, sum(valid) if valid else None))
    return result


class _Scope:
    def __init__(self, source, ids):
        self.source = source
        self.ids = ids
        self.pages = [source.pages[i] for i in sorted(ids)]
        self.changes = [row for row in source.changes if row[2] in ids]
        self.times = [row[0] for row in self.changes]
        self.edits = [row for row in source.edits if row[0] in ids]
        self.visits = {d: {i: v for i, v in rows.items() if i in ids}
                       for d, rows in source.visits.items()}

    @cached_property
    def opening(self):
        return {name: [row for i in self.ids for row in indexed.get(i, ())]
                for name, indexed in self.source.fixed.items()}

    @cached_property
    def graph(self):
        return dict(pages=[(i, name) for i, name, *_ in self.pages],
                    checked={i for i, _, _, _, body, _ in self.pages if body == "text_checked"},
                    sources=[(i, state) for i, *_, state in self.opening["sources"]],
                    tokens=[(i, kind, label) for i, _, kind, label, *_ in self.opening["tokens"]],
                    traffic=[(i, d, v) for i, d, _, v in self.opening["traffic"]],
                    edits=[(i, ts) for i, _, ts, _ in self.opening["edits"]])

    def state(self, version):
        values = {i: self.source.initial[i] for i in self.ids}
        for _, rev, i, nbytes, refs in self.changes[:version]:
            values[i] = rev, nbytes, refs
        return values


class Reference:
    def __init__(self, root):
        with duckdb.connect(":memory:", config={"threads": 1}) as db:
            def read(name, columns="*"):
                path = Path(root) / (name + ".parquet")
                return db.execute(f"SELECT {columns} FROM read_parquet(?)", [str(path)]).fetchall()

            self.pages = {row[0]: row for row in read("bizsource420/pages")}
            self.fixed = {}
            for file in ("bizsource420/sources", "bizsource420/tokens", "bizsource420/traffic",
                         "bizsource420/edits", "bizmore420/edit_size", "bizpairs420/pairs",
                         "daymatch420/cells"):
                by_id = defaultdict(list)
                for row in read(file):
                    by_id[row[0]].append(row)
                self.fixed[file.split("/")[1]] = by_id
            refs = {(i, rev): n for rows in self.fixed["sources"].values() for i, rev, _, _, n, _ in rows}
            self.initial = {i: (rev, b, refs.get((i, rev))) for i, _, rev, b, *_ in self.pages.values()}
            self.changes = sorted(read("febversions540/versions", "ts,rev,page_id,nbytes,ref_count"))
            self.edits = read("febdays540/edits")
            self.visits = defaultdict(dict)
            for page, d, ready, v in read("febdays540/traffic"):
                if ready != datetime.combine(d + 2*DAY, datetime.min.time()) or page in self.visits[d]:
                    raise ValueError("Duplicate or misdated daily observation")
                self.visits[d][page] = v
        for _, d, ready, _ in (r for group in self.fixed["traffic"].values() for r in group):
            if d >= OPEN - DAY or ready > datetime.combine(OPEN, datetime.min.time()):
                raise ValueError("Future traffic in opening data")
        self.scope = lru_cache(maxsize=16)(lambda ids: _Scope(self, ids))
        # The 32 opening questions recur throughout the month. A burst of
        # newer daily questions must not evict their expensive graph reductions.
        self._fixed = lru_cache(maxsize=1024)(self._compute)
        self._ordered = lru_cache(maxsize=512)(self._compute)
        self._graph = lru_cache(maxsize=96)(self._graph_answers)
        self._rolling = lru_cache(maxsize=48)(self._daily_answers)
        self._complete = lru_cache(maxsize=96)(self._growth)

    def answers(self, tool, params, at, ids):
        # Tool names are catalog paths. Their final components are unique in
        # this 57-query snapshot and are also the keys of the Python reducers.
        tool = tool.rsplit("/", 1)[-1]
        instant = datetime.fromisoformat(at)
        if instant.tzinfo is None:
            raise ValueError("An arrival UTC offset is required")
        when = instant.astimezone(timezone.utc).replace(tzinfo=None)
        if not OPEN <= when.date() < date(2025, 3, 1):
            raise ValueError("Arrival outside February")
        scope = self.scope(frozenset(self.pages if ids is None else ids))
        version = bisect_right(scope.times, when) if tool in CURRENT else 0
        # Ordinary tools read the most recently released full days. Relations,
        # paired revisions and coverage diagnostics describe the opening period.
        p = dict(params)
        if "start" in p:
            stop = (OPEN if tool in OPENING_ONLY else when.date()) - DAY
            width = stop - date.fromisoformat(str(p["start"]))
            if width.days not in (6, 14) or str(p["stop"]) != str(stop):
                raise ValueError("Incorrect or not yet released window")
            middle = str(stop - width // 2)
            if str(p.get("split", middle)) != middle:
                raise ValueError("Mismatched paired time windows")
            p.update(start=str(stop - width), split=middle, stop=str(stop))
        calculate = self._fixed if tool in OPENING_ONLY else self._ordered
        return list(calculate(scope.ids, tool, tuple(sorted(p.items())), version))

    def _graph_answers(self, ids, family, start, split, stop, k, min_members):
        inputs = self.scope(ids).graph
        p = dict(start=start, split=split, stop=stop, k=k, min_members=min_members)
        return (relation_answers if family == "relations" else audience_answers)(inputs, p)

    def _daily_answers(self, ids, family, lo, mid, hi, k):
        s = self.scope(ids)
        p = dict(start=str(lo), split=str(mid), stop=str(hi), k=k, threshold=5, min_members=2)
        traffic = [(i, d, v) for d, rows in s.visits.items() if lo <= d < hi for i, v in rows.items()]
        edits = [(i, ts) for i, _, ts, _ in s.edits if lo <= ts.date() < hi]
        if family == "rolling":
            return rolling_reference(p, s.ids, traffic, edits, {})
        return audience_answers(dict(traffic=traffic, edits=edits, pages=(), tokens=(), sources=()), p)

    def _growth(self, ids, start, split, stop):
        scope = self.scope(ids)
        days = [scope.visits[start + i*DAY] for i in range((stop-start).days)]
        earlier = (split-start).days
        complete = set.intersection(*(set(rows) for rows in days))
        changes = []
        for i in complete:
            a, b = sum(rows[i] for rows in days[:earlier]), sum(rows[i] for rows in days[earlier:])
            peak = max(range(len(days)), key=lambda j: days[j][i])
            changes.append((i, a, b, b-a, peak, days[peak][i]))
        edits = Counter(i for i, _, ts, _ in scope.edits if start <= ts.date() < split)
        later = Counter(i for i, _, ts, _ in scope.edits if split <= ts.date() < stop)
        return sorted(changes, key=lambda row: (-row[3], row[0])), edits, later

    def _compute(self, ids, tool, args, version):
        s = self.scope(ids)
        # Existing reducers compute multiple outputs at once. Defaults fill only
        # unrelated sibling outputs and never override a supplied binding.
        p = dict(start="2025-01-17", split="2025-01-24", stop="2025-01-31",
                 k=10, min_members=2, min_days=2, min_edits=1, min_bytes=2048,
                 threshold=5, prefix="A")
        p.update(args)
        lo, mid, hi = (date.fromisoformat(p[key]) for key in ("start", "split", "stop"))
        k = p["k"]
        if tool in OPENING_ONLY:
            data = s.opening
            if tool in BASE_FIXED:
                return independent(dict(data, pages=s.pages), p)[tool]
            if tool in MORE_FIXED:
                cells = tool in {"unmatched_runs", "daily_coverage", "edited_missing"}
                tokens = tool in {"category_uncited", "singleton_categories", "category_overlap", "link_prefix"}
                inputs = dict(data, pages=s.pages, cells=data["cells"] if cells else (),
                              tokens=data["tokens"] if tokens else ())
                return reduce_facts(inputs, p)[tool]
            if tool in RELATIONS | AUDIENCE_FIXED:
                family = "relations" if tool in RELATIONS else "audience"
                return self._graph(ids, family, p["start"], p["split"], p["stop"], k, p["min_members"])[tool]
            if tool in VERSIONS:
                return _differences(data["pairs"], lo, hi, tool == "revision_changes")
            return revision_answers(data["pairs"], s.graph["traffic"], p)[tool]
        if tool == "ref_distribution":
            bands = Counter("unknown" if n is None else "zero" if n == 0 else
                            "low" if n < p["threshold"] else "high"
                            for _, _, n in s.state(version).values())
            return sorted(bands.items())
        if tool == "long_uncited":
            rows = [(i, rev, b) for i, (rev, b, n) in s.state(version).items()
                    if n == 0 and b is not None and b >= p["min_bytes"]]
            return sorted(rows, key=lambda row: (-row[2], row[0]))[:k]
        if tool in {"prefix_roots", "edit_days", "repeat_edits"}:
            edits = [row for row in s.edits if lo <= row[2].date() < hi]
            return independent(dict(pages=s.pages, edits=edits, sources=(), tokens=(), traffic=()), p)[tool]
        if tool == "first_seen":
            grouped = defaultdict(list)
            for page, _, ts, _ in s.edits:
                if lo <= ts.date() < hi:
                    grouped[page].append(ts)
            rows = [(i, min(seq).isoformat(timespec="seconds"), len(seq)) for i, seq in grouped.items()]
            return sorted(rows, key=lambda row: (row[1], row[0]))[:k]
        if tool in AUDIENCE_DAILY | ROLLING:
            family = "rolling" if tool in ROLLING else "audience"
            return self._rolling(ids, family, lo, mid, hi, k)[tool]
        if tool == "repeat_leaders":
            rows = [(i, d, None, v) for d, obs in s.visits.items() if lo <= d < hi for i, v in obs.items()]
            return independent(dict(pages=(), edits=(), sources=(), tokens=(), traffic=rows), p)[tool]
        growth, early, recent = self._complete(ids, lo, mid, hi)
        if tool == "growth_top":
            return [row[:4] for row in growth[:k]]
        if tool == "leader_edits":
            return [(i, delta, early[i], recent[i]) for i, _, _, delta, *_ in growth[:k]]
        if tool == "peak_day":
            best = sorted(growth, key=lambda row: (-row[5], row[0]))[:k]
            return [(i, str(lo+j*DAY), value, (hi-lo).days) for i, _, _, _, j, value in best]
        state = s.state(version)
        if tool == "attention_by_refs":
            bands = defaultdict(list)
            for i, first, last, *_ in growth:
                n = state[i][2]
                label = "unknown" if n is None else "zero" if not n else "low" if n < p["threshold"] else "high"
                bands[label].append(first + last)
            return [(label, len(items), sum(items)) for label, items in sorted(bands.items())]
        if tool not in {"check_then_rank", "rank_then_check"}:
            raise KeyError(tool)
        rows = []
        for i, _, _, delta, *_ in growth:
            edits, n = recent[i], state[i][2]
            label = ("below" if edits < p["min_edits"] else "unknown" if n is None else
                     "match" if n == 0 else "cited")
            if tool == "rank_then_check":
                rows.append((i, delta, edits, n, label))
            elif label == "match":
                rows.append((i, delta, edits))
            if len(rows) == k:
                break
        return rows
