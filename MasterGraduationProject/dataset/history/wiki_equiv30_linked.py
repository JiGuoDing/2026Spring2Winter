"""Extend the signed Wiki equivalence check to the linked30 follow-ups.

Parent and child use the same arrival's source and the same daily SQL view.
Both labels are mandatory. Strict identities keep the source label verbatim.
"""
from bisect import bisect_right
from datetime import datetime
from functools import lru_cache

import wiki_equiv30 as w
from wiki_equiv30_boundaries import Clock, group_key as original_group_key, path_for, sha
from wiki_equiv30 import require, digest


@lru_cache(maxsize=1)
def _times():
    from expanded.wiki import duckdb
    rel = "febversions540/versions.parquet"
    path = path_for(rel)
    require(sha(path) == w.ENV["source_hashes"][rel], "changed revision clock")
    with duckdb.connect(":memory:", config={"threads":1}) as db:
        return tuple(t for t, in db.execute("select ts from read_parquet(?) order by ts", [str(path)]).fetchall())


def key(r, s, mode="dependency"):
    if s.get("tool") not in w.LINKS:
        return w.key(r, s, mode)
    step = s.copy()
    label = step.pop("input_snapshot", None)
    # The original daily validator already requires source_snapshot matching
    # scope/date, parent SQL identity, all arguments, owner and active grant.
    result = w.key(r, step, mode)
    if result is None:
        return None
    obj = r["object"]
    day = r["at"][:10]
    require(r.get("action") == "linked_review" and s["source_snapshot"] == s["snapshot"], "wrong linked date")
    if obj in {"extension","universe","cohort"}:
        require(s["tool"] != "pages_gap_evidence", "unavailable wide gap inputs")
        expected = f"wiki-{obj}-v1/{day}"
    else:
        require(obj in {"all","beetles","bot","villages","football","screen","people"}, "unknown scope")
        n = bisect_right(_times(), datetime.fromisoformat(r["at"][:-1]))
        expected = f"wiki-p325-v2/{day}/revision-events-{n}"
    require(label == expected, "linked arrival label does not match the visible revisions")
    # Under dependency the source family is determined by the immutable source
    # namespace and object, and the effective day is in the checked snapshot.
    return digest([result.hex(),label]) if mode == "strict" else result


def group_key(r, s, group_prefix):
    if s.get("tool") in w.LINKS:
        require(group_prefix is None, "unexpected live version for a daily tool")
        return key(r,s)
    return original_group_key(r,s,group_prefix)
