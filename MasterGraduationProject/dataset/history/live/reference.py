"""Ordered Python answers for the 17 explicit-relation Wikimedia queries.

DuckDB reads raw Parquet columns only. A revision is selected before looking for
its token rows. In particular, an empty relation list and a missing body are
different states. The immutable title list always includes unverified pages.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import gzip
from hashlib import sha256
from heapq import nsmallest
import json
from pathlib import Path
import sys

HISTORY = Path(__file__).resolve().parents[1]
TOKEN_PATH = HISTORY / "results/live_sources/tokens.json.gz"
try:
    import duckdb
except ModuleNotFoundError:
    sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
    import duckdb

from business.audience.reference import audience_answers
from business.extended.reference import reduce_facts
from business.reference import independent
from business.relations.reference import relation_answers


BASE = {"category_counts", "shared_links"}
EXTENDED = {"extended/category_overlap", "extended/singleton_categories",
            "extended/category_uncited", "extended/link_prefix"}
AUDIENCE = {"audience/leader_sources", "audience/leader_peers", "audience/fragile_categories"}
RELATIONS = {"relations/edge_reach", "relations/reciprocal_links", "relations/two_hop_gap",
             "relations/shared_targets", "relations/topic_visits", "relations/topic_edit_concentration",
             "relations/category_exclusive", "relations/leader_link_evidence"}
TOOLS = BASE | EXTENDED | AUDIENCE | RELATIONS
WINDOWED = AUDIENCE | {"relations/topic_visits", "relations/topic_edit_concentration",
                       "relations/leader_link_evidence"}
DAY = timedelta(days=1)
START = datetime(2025, 2, 1)
END = datetime(2025, 3, 1)


def _digest(labels):
    data = json.dumps(sorted(set(labels)), ensure_ascii=False, separators=(",", ":"))
    return sha256(data.encode()).hexdigest()


def _verify_changes(payload, ledger, initial):
    """Check the exported version ledger against the original and its token sets."""
    versions = [(page, rev, datetime.fromisoformat(ts), *other)
                for page, rev, ts, *other in payload["versions"]]
    order = lambda row: (row[2], row[1])
    if sorted(versions, key=order) != sorted(ledger, key=order):
        raise ValueError("Revision ledger differs from febversions540")
    by_revision = defaultdict(list)
    for page, rev, kind, target, lo, hi in payload["rows"]:
        if kind not in {"ref", "category", "link"} or not 0 <= lo < hi:
            raise ValueError("Unexpected explicit token")
        by_revision[page, rev].append((page, rev, kind, target, lo, hi))
    previous = dict(initial)
    for page, rev, ts, parent, state, size, count, _, cats, links in sorted(ledger, key=order):
        if not START <= ts < END or previous.get(page) != parent:
            raise ValueError("Interrupted revision chain")
        previous[page] = rev
        tokens = by_revision.pop((page, rev), [])
        if state == "known":
            if (sum(t[2] == "ref" for t in tokens) != count
                    or _digest(t[3] for t in tokens if t[2] == "category") != cats
                    or _digest(t[3] for t in tokens if t[2] == "link") != links
                    or len({(t[2], t[4], t[5]) for t in tokens}) != len(tokens)):
                raise ValueError(f"Unexpected relation or reference count in revision {rev}")
        elif tokens or any(x is not None for x in (size, count, cats, links)):
            raise ValueError("Unverified revision supplied evidence")
        yield ts, rev, page, size, count, tokens
    if by_revision:
        raise ValueError("Token without an associated revision")


def _parameters(tool, bound, when):
    # The existing reducers also compute sibling results. These defaults give
    # unused sibling arguments valid types, without bringing in extra facts.
    p = dict(start="2025-01-17", split="2025-01-24", stop="2025-01-31", k=10,
             prefix="A", min_members=2, min_days=2, min_edits=1, min_bytes=2048, threshold=5)
    p.update(bound)
    if tool in WINDOWED:
        stop = when.date() - DAY
        start = date.fromisoformat(str(bound["start"]))
        width = stop - start
        split = start + width // 2
        if (width.days not in (6, 14) or str(bound["stop"]) != str(stop)
                or str(bound.get("split", split)) != str(split)):
            raise ValueError("Unexpected or unreleased observation day")
        p.update(start=str(start), split=str(split), stop=str(stop))
    elif {"start", "stop", "split"}.intersection(bound):
        raise ValueError("Window supplied for a point-in-time question")
    return p


def _reach(ids, titles, checked, links):
    # Each row is a distinct (origin, name). Unknown pages can still be link
    # targets, and names outside the selected watchlist are unmatched.
    local = {titles[i]: i for i in ids}
    parsed = {i for i, _ in checked}
    counts = Counter()
    origins, targets = defaultdict(set), defaultdict(set)
    for pair in checked:
        page = pair[0]
        for name in links.get(pair, ()):
            target = local.get(name)
            group = ("outside_or_unmatched" if target is None else "self" if target == page
                     else "local_checked" if target in parsed else "local_unchecked")
            counts[group] += 1
            origins[group].add(page)
            targets[group].add(name)
    return [(g, n, len(origins[g]), len(targets[g])) for g, n in sorted(counts.items())]


def _shared(checked, links, cats, p, targets):
    # A dedicated traversal avoids building all unrelated two-hop paths and
    # coverage reports for shared-link questions. Both sides count pages once.
    minimum, k = p["min_members"], p["k"]
    if targets:
        sizes = Counter()
        for pair in checked:
            sizes.update(links.get(pair, ()))
        groups = {t: set() for t, n in sizes.items() if n >= minimum}
        for pair in checked:
            labels = cats.get(pair, ())
            for t in links.get(pair, ()):
                if t in groups:
                    groups[t].update(labels)
        rows = ((t, sizes[t], len(labels)) for t, labels in groups.items())
        return nsmallest(k, rows, key=lambda x: (-x[2], -x[1], x[0]))
    members = defaultdict(list)
    for pair in checked:
        for label in cats.get(pair, ()):
            members[label].append(pair)

    def candidates():
        for label, pairs in members.items():
            if len(pairs) >= minimum:
                counts = Counter()
                for pair in pairs:
                    counts.update(links.get(pair, ()))
                for t, n in counts.items():
                    if n >= minimum:
                        yield label, t, n
    return nsmallest(k, candidates(), key=lambda x: (-x[2], x[0], x[1]))


class Ref:
    def __init__(self, root):
        with duckdb.connect(":memory:", config={"threads": 1}) as db:
            def read(name, columns):
                path = Path(root) / (name + ".parquet")
                return db.execute(f"SELECT {columns} FROM read_parquet(?)", [str(path)]).fetchall()

            pages = read("bizsource420/pages", "page_id,title,rev,nbytes,body")
            sources = read("bizsource420/sources", "page_id,rev,ref_count,parsed")
            tokens = read("bizsource420/tokens", "page_id,rev,kind,target,begin_char,end_char")
            ledger = read("febversions540/versions", "page_id,rev,ts,parent,state,nbytes,ref_count,"
                          "source_digest,category_digest,link_digest")
            self.edits = read("febdays540/edits", "page_id,ts")
            self.traffic = defaultdict(list)
            for i, day, ready, v in read("febdays540/traffic", "page_id,day_utc,ready,visits"):
                if ready != datetime.combine(day + 2*DAY, datetime.min.time()):
                    raise ValueError("Unexpected traffic release")
                self.traffic[day].append((i, day, v))
        self.titles = {i: title for i, title, *_ in pages}
        self.initial = {i: rev for i, _, rev, *_ in pages}
        refs = {(i, rev): n for i, rev, n, parsed in sources if parsed == "ok"}
        self.known = {}
        for i, _, rev, size, body in pages:
            if (body == "text_checked") != ((i, rev) in refs):
                raise ValueError("Conflicting opening source status")
            if body == "text_checked":
                self.known[i, rev] = (size, refs[i, rev])
        self.category = defaultdict(list)
        self.link = defaultdict(list)
        self._index(tokens)
        self.events = []
        with gzip.open(TOKEN_PATH, "rt", encoding="utf8") as stream:
            payload = json.load(stream)
        for ts, rev, i, size, count, rows in _verify_changes(payload, ledger, self.initial):
            self.events.append((ts, rev, i))
            if count is not None:
                self.known[i, rev] = (size, count)
            self._index(rows)
        self.distinct_cats = {pair: frozenset(t[3] for t in rows) for pair, rows in self.category.items()}
        self.distinct_links = {pair: frozenset(t[3] for t in rows) for pair, rows in self.link.items()}
        # No executor views, data structures or materialized answers are read.
        self._timeline = lru_cache(maxsize=16)(self._scope_events)
        self._ordered = lru_cache(maxsize=512)(self._answer)

    def _index(self, tokens):
        for row in tokens:
            i, rev, kind, *_ = row
            if (i, rev) not in self.known:
                raise ValueError("Unverified page has relation rows")
            if kind == "category":
                self.category[i, rev].append(row)
            elif kind == "link":
                # Preserve repeated occurrences for link_prefix.
                self.link[i, rev].append(row)

    def _scope_events(self, ids):
        events = [(ts, rev, i) for ts, rev, i in self.events if i in ids]
        return [row[0] for row in events], events

    def answers(self, tool, bound, at, ids):
        if tool not in TOOLS:
            raise KeyError(tool)
        instant = datetime.fromisoformat(at)
        if instant.tzinfo is None:
            raise ValueError("An explicit arrival UTC offset is required")
        when = instant.astimezone(timezone.utc).replace(tzinfo=None)
        if not START <= when < END:
            raise ValueError("Outside February")
        p = _parameters(tool, bound, when)
        scope = frozenset(self.initial if ids is None else ids)
        times, _ = self._timeline(scope)
        return list(self._ordered(scope, bisect_right(times, when), tool, tuple(sorted(p.items()))))

    def _answer(self, ids, event_count, tool, args):
        p = dict(args)
        key = tool.split("/")[-1]
        latest = {i: self.initial[i] for i in ids}
        for _, rev, page in self._timeline(ids)[1][:event_count]:
            latest[page] = rev
        checked = {(i, rev): self.known[i, rev] for i, rev in latest.items() if (i, rev) in self.known}
        if key == "edge_reach":
            return _reach(ids, self.titles, checked, self.distinct_links)
        if key in {"shared_links", "shared_targets"}:
            return _shared(checked, self.distinct_links, self.distinct_cats, p, key == "shared_targets")
        categories = (t for pair in checked for t in self.category.get(pair, ()))
        links = (t for pair in checked for t in self.link.get(pair, ()))
        if tool in BASE | EXTENDED:
            pages = [(i, self.titles[i], rev, b) for (i, rev), (b, _) in checked.items()]
            sources = [(i, rev, None, None, count, "ok") for (i, rev), (_, count) in checked.items()]
            if tool in BASE:
                return independent(dict(pages=pages, sources=sources, tokens=categories, traffic=(), edits=()), p)[key]
            tokens = links if key == "link_prefix" else categories
            return reduce_facts(dict(pages=pages, sources=sources, tokens=tokens, cells=(), edit_size=()), p)[key]
        pages = [(i, self.titles[i]) for i in ids]
        parsed = {i for i, _ in checked}
        if key in {"leader_peers", "fragile_categories", "category_exclusive", "topic_visits",
                   "topic_edit_concentration"}:
            rows = categories
        elif key in {"reciprocal_links", "two_hop_gap"}:
            names = {name for i, name in pages}
            rows = (t for t in links if t[3] in names)
        else:
            rows = links
        traffic = edits = ()
        if tool in WINDOWED:
            start, stop = date.fromisoformat(p["start"]), date.fromisoformat(p["stop"])
            if key == "topic_edit_concentration":
                edits = ((i, t) for i, t in self.edits if i in ids and start <= t.date() < stop)
            else:
                traffic = (row for day, obs in self.traffic.items() if start <= day < stop
                           for row in obs if row[0] in ids)
                if key == "leader_link_evidence":
                    # An incomplete source cannot reach a growth leaderboard.
                    # All titles remain eligible as targets, even without traffic.
                    traffic = list(traffic)
                    counts = Counter(i for i, day, v in traffic)
                    eligible = {i for i, n in counts.items() if n == (stop-start).days}
                    rows = (t for pair in checked if pair[0] in eligible for t in self.link.get(pair, ()))
        data = dict(pages=pages, sources=[(i, "ok") for i in parsed], checked=parsed,
                    tokens=((t[0], t[2], t[3]) for t in rows), traffic=traffic, edits=edits)
        return (audience_answers if tool in AUDIENCE else relation_answers)(data, p)[key]
