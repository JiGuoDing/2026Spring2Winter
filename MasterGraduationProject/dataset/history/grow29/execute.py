"""Four paired, single-thread, CPU-only SQL workers. All new evidence stays in grow29."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from queue import Empty, Queue
from threading import Lock
from time import monotonic
import json
import sys
import msvcrt

from grow29.cohorts import PRIVATE, TARGET, PIN, base, g, require, save, digest, lines
from live.replay import scopes
from scale import execute, remote
from unified.generate import load_lines

WIDTH = 96
HOSTS = {"gpu04":"339d0b061cbdfeac6bad030fdb840e713405bf5d46cc96969a30cd78aa8d9653",
         "gpu05":"9f4b94a0811941f653380ba82359c424f87ee07718483b2fbc98a9e80f026e33"}


def verify_inputs():
    base()
    doc = g.data(PRIVATE/"queue.json")
    require(doc["parent"] == PIN and doc["target"] == TARGET and
            [e["wave"] for e in doc["entries"]] == list(range(13,24)) and
            all(e["always_needed"] for e in doc["entries"]) and
            doc["entries"][-2]["high"] < TARGET <= doc["entries"][-1]["low"], "stop bounds")
    for host, expected in HOSTS.items():
        files = {k: sha256(blob).hexdigest() for k, blob in remote._payload(host).items()}
        require(sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                == expected, "different host package")
    code = execute.files()
    for module in ["grow29/execute.py", "grow29/cohorts.py"]:
        code[module] = digest(g.HISTORY / module)
    src = dict(code=code, origin=PIN, hosts=HOSTS, queue=digest(PRIVATE/"queue.json"), width=WIDTH)
    save(PRIVATE/"execution.json", src)
    return doc["entries"], src


def run():
    start = monotonic()
    objects = scopes(g.OUT)
    entries, source = verify_inputs()
    pending = Queue()
    lock = Lock()
    for entry in entries:
        n = entry["wave"]
        folder = PRIVATE / str(n)
        require(entry == g.data(folder/"plan.json") and digest(folder/"rows.jsonl.gz") == entry["rows_sha256"],
                "schedule changed")
        blocks = folder / "blocks"
        blocks.mkdir(exist_ok=True)
        rows = load_lines(folder / "rows.jsonl.gz")
        require(len(rows) == entry["regular"], "truncated wave")
        for i in range(0, len(rows), WIDTH):
            receipt = blocks / f"{i:04}.json"
            chunk = rows[i:i+WIDTH]
            if receipt.exists():
                require(g.data(receipt) == dict(offset=i, count=len(chunk),
                                               sha256=digest(blocks/f"{i:04}.jsonl.gz")), "block drift")
            else:
                pending.put((n, i, blocks, chunk))
    print("pending", pending.qsize(), "workers", 4, flush=True)

    def consume(worker):
        with remote.Pair() as pair:
            require({h: f["manifest_sha256"] for h, f in pair.manifest.items()} == HOSTS, "backend mismatch")
            with lock:
                save(PRIVATE / "environment.json", pair.manifest)
            print("ready", worker, round(monotonic()-start,2), flush=True)
            while True:
                try:
                    n, i, folder, batch = pending.get_nowait()
                except Empty:
                    return
                results = list(execute.run_block(pair, batch, objects))
                require(len(results) == len(batch), "lost results")
                path = folder / f"{i:04}.jsonl.gz"
                lines(path, results)
                save(folder/f"{i:04}.json", dict(offset=i, count=len(batch), sha256=digest(path)))
                print("block", worker, n, i, len(batch), pending.qsize(), round(monotonic()-start,2), flush=True)

    if not pending.empty():
        with ThreadPoolExecutor(max_workers=4) as executor:
            jobs = [executor.submit(consume, worker) for worker in range(4)]
            for job in jobs:
                job.result()
    require(verify_inputs()[1] == source, "deployment changed")
    print("completed", round(monotonic()-start,2), flush=True)


if __name__ == "__main__":
    with (PRIVATE / "execution.lock").open("a+b") as guard:
        guard.seek(0)
        msvcrt.locking(guard.fileno(),msvcrt.LK_NBLCK,1)
        run()
