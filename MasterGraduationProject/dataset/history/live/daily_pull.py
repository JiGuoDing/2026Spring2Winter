"""Read-only, one-thread extraction from the signed gpu04 partitions.

The remote interpreter only returns sparse observation evidence and sizes via
stdout. No remote files are created. Run once, from a host with SSH access.
"""
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
import gzip
import json
import subprocess
import sys

ROOT = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
HISTORY = Path(__file__).resolve().parents[1]
OUT = HISTORY / "results/live_sources"
INPUT = "d82ea594f187c260582fe047aab6e07fb490bd5ceb297e7c6f0de35fa0ccb171"


def read_remote(pins):
    import sys, json, hashlib, gzip
    from datetime import date, timedelta
    from pathlib import Path
    sys.path.insert(0, "runtime/python313")
    import duckdb
    assert __debug__ and duckdb.__version__ == "1.4.3"
    db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "2GB",
                                           "max_temp_directory_size": "0B"})

    def checked(path, expected):
        with open(path, "rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == expected, path
        return path

    pages = checked("bizsource420/pages.parquet", pins["pages"])
    db.execute("CREATE TABLE roster AS SELECT page_id,title FROM read_parquet(?)", [pages])
    assert db.execute("SELECT count(*), count(distinct page_id), count(distinct title) FROM roster").fetchone() == (12596,)*3
    edits = checked("febdays540/edits.parquet", pins["edits"])
    db.execute("CREATE TABLE edited AS FROM read_parquet(?)", [edits])
    sizes = []
    for month, field in (("2025-01", "jan"), ("2025-02", "feb")):
        path = checked("partitions/events/" + month + ".parquet", pins[field])
        sizes.extend(db.execute("""
            SELECT e.rev, v.nbytes FROM read_parquet(?) v
            JOIN edited e ON e.page_id=v.page_id AND e.rev=v.rev AND e.ts=v.ts
                             AND e.parent IS NOT DISTINCT FROM v.parent
            JOIN roster p ON p.page_id=v.page_id AND p.title=v.title
            WHERE v.entity='revision' AND v.ns=0
        """, [path]).fetchall())
    assert len(sizes) == len(dict(sizes)) == 1893
    assert all(b is None or b >= 0 for r,b in sizes)
    result = dict(source=pins, sizes=sorted(sizes), days={}, duckdb=duckdb.__version__)
    for day, data in sorted(pins["days"].items()):
        path = checked("partitions/views/" + day + ".parquet", data["sha256"])
        d = date.fromisoformat(day)
        ready = d + 2*timedelta(days=1)
        assert data["ready"] == f"{ready}T00:00:00Z"
        db.execute(f"CREATE OR REPLACE VIEW day_rows AS FROM '{path}'")
        facts = db.execute("""
            SELECT count(*), sum(visits), countif(page_id IS NULL), countif(visits=0),
                   countif(day_utc IS DISTINCT FROM ?::DATE OR ready IS DISTINCT FROM ?::TIMESTAMP
                           OR visits IS NULL OR visits < 0) FROM day_rows
        """, [d, ready]).fetchone()
        assert facts[:2] == (data["rows"], data["visits"]) and facts[-1] == 0
        rows = db.execute("""
            WITH byname AS (
                SELECT p.page_id, sum(visits) FILTER (WHERE d.page_id=p.page_id) AS exact_visits,
                       sum(visits) FILTER (WHERE d.page_id IS NULL) AS unnumbered,
                       sum(visits) FILTER (WHERE d.page_id<>p.page_id) AS other_id
                FROM day_rows d JOIN roster p ON d.title=p.title GROUP BY p.page_id
            ), byid AS (
                SELECT page_id, sum(visits) AS alias_visits FROM day_rows d
                JOIN roster p USING(page_id) WHERE d.title IS DISTINCT FROM p.title GROUP BY page_id
            )
            SELECT page_id, exact_visits, unnumbered, other_id, alias_visits
            FROM byname FULL JOIN byid USING(page_id) ORDER BY page_id
        """).fetchall()
        result["days"][day] = {"stats": facts, "matches": rows}
        print(day, len(rows), file=sys.stderr, flush=True)
    sys.stdout.buffer.write(gzip.compress(json.dumps(result, separators=(",", ":")).encode(), mtime=0))


def pull():
    import inspect
    data = (HISTORY / "results/febdays540.json").read_bytes()
    if sha256(data).hexdigest() != INPUT:
        raise ValueError("source receipt changed")
    report = json.loads(data)["report"]
    facts = report["inputs"]
    pins = {k: facts[k] for k in ("days", "jan", "feb")}
    pins.update(pages=facts["facts"]["pages"]["sha256"], edits=report["tables"]["edits"]["sha256"])
    expected = {(date(2025, 1, 17) + timedelta(days=i)).strftime("%Y%m%d") for i in range(41)}
    if set(pins["days"]) != expected:
        raise ValueError("date coverage")
    output = OUT / "daily_capture.json.gz"
    if output.exists():
        raise FileExistsError(output)
    source = inspect.getsource(read_remote) + f"\nread_remote({pins!r})\n"
    command = (f"cd {ROOT} && exec nice -n 19 ionice -c 3 env CUDA_VISIBLE_DEVICES='' "
               "OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 "
               "/data1/jgd/software/miniconda3/bin/python -B -I -u -")
    proc = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                           "-o", "ServerAliveInterval=12", "-o", "ServerAliveCountMax=4", "gpu04", command],
                          input=source.encode(), stdout=subprocess.PIPE, check=True)
    result = json.loads(gzip.decompress(proc.stdout))
    if result["source"] != pins or set(result["days"]) != expected:
        raise ValueError("incomplete source")
    OUT.mkdir(exist_ok=True)
    with output.open("xb") as f:
        f.write(proc.stdout)
    print("daily_capture.json.gz", sha256(proc.stdout).hexdigest(), len(proc.stdout))


if __name__ == "__main__":
    pull()
