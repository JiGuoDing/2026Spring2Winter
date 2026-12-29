"""Check both ordered SQL stages, then open and execute reviews for each complete cohort."""
from collections import Counter
from hashlib import sha256
from time import monotonic, sleep
import gc
import msvcrt

from grow29.cohorts import PRIVATE, PIN, plan, base, bound, g, save, lines, digest, require
from live.replay import scopes
from scale.replay import validate
from track import build, policy
from unified.generate import load_lines


def wait_for(path, seconds=14400):
    until = monotonic() + seconds
    while not path.exists() or not path.stat().st_size:
        if monotonic() > until:
            raise TimeoutError(path)
        sleep(2)
    return g.data(path)


def batches(folder, total, width):
    blocks = folder / "blocks"
    for i in range(0, total, width):
        check = wait_for(blocks / f"{i:04}.json")
        path = blocks / f"{i:04}.jsonl.gz"
        length = min(width, total - i)
        require(check == dict(offset=i, count=length, sha256=digest(path)), "block contents changed")
        part = load_lines(path)
        require(len(part) == length, "block length")
        yield from part


def regular(entry, width, objects, folder):
    n = entry["wave"]
    group, rows = plan(n)
    require(entry["regular"] == len(rows) and entry["max_follow_ups"] == bound(rows) and
            entry == g.data(folder / "plan.json") and g.data(folder / "group.json") == group and
            rows == load_lines(folder / "rows.jsonl.gz"), "cohort schedule changed")
    trace = list(batches(folder, len(rows), width))
    for r, t in zip(rows, trace, strict=True):
        validate(r, t, objects)
    lines(folder / "trace.jsonl.gz", trace)
    info = dict(wave=n, users=60, count=len(rows), statuses=Counter(t["status"] for t in trace),
                calls_by_script=Counter(s["tool"] for t in trace for s in t["steps"] if s["sql_calls"]),
                sql_calls=sum(s["sql_calls"] for t in trace for s in t["steps"]),
                trace_sha256=digest(folder / "trace.jsonl.gz"), group_sha256=entry["group_sha256"],
                rows_sha256=entry["rows_sha256"], environment_sha256=digest(PRIVATE / "environment.json"))
    return info, zip(rows, trace, strict=True)


class Incoming:
    """Keep one local DuckDB connection per review type. Never share query results."""
    def __init__(self):
        self.sources = {}
        self.done = []
        self.seen = 0

    def __len__(self):
        return self.seen

    def __iter__(self):
        previous = base()
        source = g.data(PRIVATE / "execution.json")
        queue = g.data(PRIVATE / "queue.json")
        require(source["origin"] == PIN and digest(PRIVATE / "queue.json") == source["queue"], "queue drift")
        objects = scopes(g.OUT)
        events = build.events()
        require(build.validate_sources() == previous["inputs"], "history input drift")
        environment = wait_for(PRIVATE / "environment.json")
        require(environment == g.data(g.OUT / "dual/environment.json"), "remote runtime differs from signed v5")
        keys = build.code(False)
        for name in ("grow29/reviews.py", "scale/replay.py", "live/replay.py", "scale/check.py"):
            keys[name] = digest(g.HISTORY / name)
        save(PRIVATE/"review_inputs.json", keys)
        for entry in queue["entries"]:
            n = entry["wave"]
            folder = PRIVATE / str(n)
            print("checking", n, flush=True)
            info, pairs = regular(entry, source["width"], objects, folder)
            reviews, cases, sources = policy.plan(pairs, *events)
            require(len(reviews) <= entry["max_follow_ups"], "invalid bound")
            lines(folder / "cases.jsonl.gz", cases)
            lines(folder / "reviews.jsonl.gz", reviews)
            self.sources.clear()
            self.sources.update(sources)
            self.seen += len(reviews)
            print("planned", n, info["count"], len(reviews), flush=True)
            if (folder / "review_trace.jsonl.gz").exists():
                self.done = load_lines(folder / "review_trace.jsonl.gz")
            else:
                yield from reviews
            for r, t in zip(reviews, self.done, strict=True):
                require(t == build.checked(r, sources[r["case_source"]], t["steps"]), "review receipt drift")
            lines(folder / "review_trace.jsonl.gz", self.done)
            info.update(reviews=len(reviews), review_sql_calls=2*len(reviews),
                        reviews_by_domain=Counter(r["scope"] for r in reviews),
                        states=Counter(c["state"] for c in cases),
                        cases_sha256=digest(folder / "cases.jsonl.gz"),
                        reviews_sha256=digest(folder / "reviews.jsonl.gz"),
                        review_trace_sha256=digest(folder / "review_trace.jsonl.gz"))
            save(folder / "summary.json", info)
            print("verified", n, info["count"], info["sql_calls"], info["reviews"], info["review_sql_calls"],
                  digest(folder / "summary.json"), flush=True)
            self.done.clear()
            gc.collect()
        require(all(digest(g.HISTORY / name) == h for name, h in keys.items()), "review code changed")


def run():
    todo = Incoming()
    for r, t in build.run_requests(todo, todo.sources):
        todo.done.append(t)
    print("reviews complete", todo.seen, flush=True)


if __name__ == "__main__":
    with (PRIVATE / "reviews.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        run()
