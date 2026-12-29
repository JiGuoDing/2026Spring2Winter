"""Consecutive complete cohorts. Bound the first crossing without reading future SQL."""
from collections import Counter
from pathlib import Path
import json
from scale import generate as g
from track import policy
from unified.generate import pin, save, digest, lines
from unified.replay import require

TARGET = 100000
BASE = g.RESULTS / "track29_w12"
ROOT = g.RESULTS / "grow29"
PRIVATE = g.HISTORY / "private/grow29"
PIN = "dba56fbd0ad730d14fbb618e1243bf91e4914aba938c2b14df3a16391a708c52"


def base():
    require(digest(BASE / "summary.json") == PIN, "prior summary changed")
    s = g.data(BASE / "summary.json")
    require(s["waves"] == [11, 12] and s["counts"]["combined"]["requests"] == 58630, "wrong parent")
    return s


def plan(n):
    require(type(n) is int and n >= 13, "invalid cohort")
    members, rows = g.plan_wave(n)
    rows.sort(key=lambda r: (r["at"], r["id"]))
    g.validate(rows, [])
    owners = {u["user"] for u in members["users"]}
    require(len(owners) == 60 and owners == {r["user"] for r in rows}, "incomplete users")
    require(Counter(user.split("-")[0] for user in owners) == g.SETTINGS["added_users"], "tenant counts")
    require({r["at"][:10] for r in rows} == {f"2025-02-{i:02}" for i in range(1,29)}, "incomplete month")
    return members, rows


def bound(rows):
    # At most one follow-up per detailed demand. Ignore authorizations, missing and duplicated events.
    return sum(r["action"] != "resend" and r["intent"] in policy.PAGES + policy.COMPANIES for r in rows)


def queue():
    start = base()["counts"]["combined"]["requests"]
    low, high = start, start
    PRIVATE.mkdir(parents=True, exist_ok=True)
    entries = []
    while low < TARGET:
        n = len(entries) + 13
        members, rows = plan(n)
        folder = PRIVATE / str(n)
        folder.mkdir(exist_ok=True)
        save(folder / "group.json", members)
        lines(folder / "rows.jsonl.gz", rows)
        estimate = bound(rows)
        entry = dict(wave=n, users=60, regular=len(rows), max_follow_ups=estimate,
                     always_needed=high < TARGET, low=low+len(rows), high=high+len(rows)+estimate,
                     group_sha256=digest(folder / "group.json"), rows_sha256=digest(folder / "rows.jsonl.gz"))
        save(folder / "plan.json", entry)
        entries.append(entry)
        print(entry, flush=True)
        low, high = entry["low"], entry["high"]
    save(PRIVATE / "queue.json", dict(parent=PIN, start=start, target=TARGET, entries=entries))


if __name__ == "__main__":
    queue()
