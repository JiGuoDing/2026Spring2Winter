"""Generate only February revision tokens, using authenticated opening data and ledger.

Run python -B -m live.token_build from dataset/history. An existing output is never replaced.
"""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HISTORY = Path(__file__).resolve().parents[1]
DEST = HISTORY / "results/live_sources/tokens.json.gz"
ROOT = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
RECEIPT = "4868ca4cb985a6a88a047e65e127000149f1b3823b5a2e50afbb80439b2725f4"
COLUMNS = "page_id rev kind target begin_char end_char".split()
VERSION_COLUMNS = "page_id rev ts parent state nbytes ref_count source_digest category_digest link_digest".split()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def packed(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def require(test, message):
    if not test:
        raise ValueError(message)


def read_ledger(files):
    try:
        import duckdb
    except ModuleNotFoundError:
        sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
        import duckdb
    db = duckdb.connect(":memory:", config={"threads": 1, "memory_limit": "256MB",
                                           "max_temp_directory_size": "0B"})
    for key, expected in files.items():
        if not key.endswith(".parquet"):
            continue
        path = HISTORY / "private/unified_wiki" / key
        require(sha(path.read_bytes()) == expected, key)
        db.execute(f"CREATE TABLE {path.stem} AS SELECT * FROM read_parquet(?)", [str(path)])
    ledger = db.execute(f"SELECT {','.join(VERSION_COLUMNS)}, previous_state FROM versions ORDER BY ts,rev").fetchall()
    initial = db.execute("""SELECT page_id,rev,body,parsed FROM pages LEFT JOIN sources USING(page_id,rev)""").fetchall()
    db.close()
    previous = {i: (r, "known" if (body, parsed) == ("text_checked","ok") else "opening_unknown")
                for i,r,body,parsed in initial}
    require(len(previous) == 12596 and len(ledger) == 1233, "Roster or update count changed")
    versions = []
    for page,rev,t,parent,state,*facts,prev in ledger:
        require(datetime(2025,2,1) <= t < datetime(2025,3,1), "Unexpected revision timestamp")
        require(previous[page] == (parent,prev), "Version chain mismatch")
        previous[page] = (rev,state)
        versions.append([page,rev,t.isoformat(),parent,state,*facts])
    return versions


def source():
    data = (HISTORY / "results/febversions540.json").read_bytes()
    require(sha(data) == RECEIPT, "Changed ledger receipt")
    receipt = json.loads(data)["report"]
    scope = receipt["inputs"]
    files = {k.split("/",1)[1]: h for k,h in scope["shard"].items()}
    files.update({f"bizsource420/{name}.parquet": scope["facts"][name]["sha256"]
                  for name in ("pages","sources")})
    files["febversions540/versions.parquet"] = receipt["sha256"]
    versions = read_ledger(files)
    require(Counter(row[4] for row in versions) == receipt["states"], "Invalid revision states")
    archive = (HISTORY / "pack_history.py").read_bytes()
    require(sha(archive) == scope["codec"], "Changed decoder")
    program = archive.decode()
    decode = "import ctypes as ct\n" + program[program.index("z=ct.CDLL"):program.index("def chunks")]
    rules = (HISTORY.parent / "wikimedia_pilot/rules.py").read_text(encoding="utf8")
    helper = "import re,hashlib\n" + rules[rules.index("END=r"):rules.index("if __name__")]
    helper += (HISTORY / "business/lexical.py").read_text(encoding="utf8")
    require(sha(helper.encode()) == scope["helper_sha256"], "Changed parser")
    header = f"ROOT={ROOT!r}\nFILES={files!r}\nLEDGER={versions!r}\n"
    remote = Path(__file__).with_name("token_extract.py").read_text(encoding="utf8")
    body = (header + decode + helper + "\n" + remote).encode()
    meta = dict(files=files, receipt_sha256=RECEIPT, probe_sha256=sha(body),
                builder_sha256=sha(Path(__file__).read_bytes()), codec=scope["codec"],
                lexical_sha256=scope["helper_sha256"], upstream_feb=scope["feb"])
    return body, versions, meta


def check(versions, rows):
    ledger = {row[1]: row for row in versions}
    require(len(ledger) == len(versions), "Duplicate revision")
    values = defaultdict(lambda: defaultdict(set))
    refs, counts = Counter(), Counter()
    last = None
    for page,rev,kind,target,start,end in rows:
        require(rev in ledger and ledger[rev][0] == page and ledger[rev][4] == "known", "Unverified token")
        require(kind in ("category","link","ref") and isinstance(target,str)
                and bool(target) == (kind != "ref"), "Bad token kind or target")
        require(type(start) is int and type(end) is int and 0 <= start < end <= ledger[rev][5],
                "Bad source span")
        key = page,rev,start,kind
        require(last is None or key > last, "Duplicate or out-of-order occurrence")
        last = key
        counts[kind] += 1
        if kind == "ref":
            refs[rev] += 1
        else:
            values[rev][kind].add(target)
    distinct = Counter()
    empty = 0
    for page,rev,ts,parent,state,size,n,body,categories,links in versions:
        if state != "known":
            require(all(x is None for x in (size,n,body,categories,links)), "Stale unknown metadata")
            continue
        require(refs[rev] == n, "Wrong reference count")
        for kind, digest in (("category",categories), ("link",links)):
            targets = values[rev][kind]
            require(sha(packed(sorted(targets))) == digest, "Wrong target set")
            distinct[kind] += len(targets)
        empty += not (values[rev]["category"] or values[rev]["link"])
    return dict(states=Counter(r[4] for r in versions), token_counts=counts, known_without_edges=empty,
                repeated={k: counts[k]-distinct[k] for k in ("category","link")})


def main():
    if DEST.exists():
        raise FileExistsError(DEST)
    body, versions, inputs = source()
    command = (f"cd {ROOT} && env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 "
               "MKL_NUM_THREADS=1 nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -I -")
    response = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                               "gpu04", command], input=body, stdout=subprocess.PIPE, check=True)
    obj = json.loads(gzip.decompress(response.stdout))
    rows = obj.pop("rows")
    checks = check(versions, rows)
    require(obj["bodies_verified"] == checks["states"]["known"], "Missed known revisions")
    checks.update(obj)
    output = dict(inputs=inputs, checks=checks, version_columns=VERSION_COLUMNS, versions=versions,
                  columns=COLUMNS, rows=rows, rows_sha256=sha(packed(rows)), timezone="UTC",
                  positions="Unicode code points [begin_char, end_char)", requests_generated=False)
    blob = gzip.compress(packed(output), compresslevel=6, mtime=0)
    DEST.parent.mkdir(exist_ok=True)
    with DEST.open("xb") as f:
        f.write(blob)
    require(DEST.read_bytes() == blob, "Output changed")
    print(json.dumps(dict(bytes=len(blob), sha256=sha(blob), checks=checks)))


if __name__ == "__main__":
    main()
