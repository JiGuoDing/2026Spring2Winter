"""Read-only p325 probe. Run from dataset/history: python -B -m rolling_inputs.build"""
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess

HISTORY = Path(__file__).resolve().parents[1]
DEST = HISTORY / "results/rolling_inputs_jan31/pairs.json"
ROOT = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
RECEIPTS = {
    "bizpairs420": "21451186b67aa06d9309e182aadf395c9ac02aead5635d965b1f666a0e92750f",
    "febdays540": "d82ea594f187c260582fe047aab6e07fb490bd5ceb297e7c6f0de35fa0ccb171",
    "febversions540": "4868ca4cb985a6a88a047e65e127000149f1b3823b5a2e50afbb80439b2725f4",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def signed_source():
    receipts = {}
    for label, expected in RECEIPTS.items():
        data = (HISTORY / "results" / (label + ".json")).read_bytes()
        if sha(data) != expected:
            raise ValueError(label)
        receipts[label] = json.loads(data)["report"]
    old, calendar, changes = (receipts[k] for k in RECEIPTS)
    scope = changes["inputs"]
    if not (scope["shard"] == old["inputs"]["shard"] and scope["codec"] == old["inputs"]["codec"]
            and all(scope[k] == calendar["inputs"][k] for k in ("jan", "feb", "facts"))):
        raise ValueError("Different source releases")
    archive = (HISTORY / "pack_history.py").read_bytes()
    if sha(archive) != scope["codec"]:
        raise ValueError("Changed codec")
    source = archive.decode()
    decoder = "import ctypes as ct\n" + source[source.index("z=ct.CDLL"):source.index("def chunks")]
    rules = (HISTORY.parent / "wikimedia_pilot/rules.py").read_text(encoding="utf8")
    helper = "import re,hashlib\n" + rules[rules.index("END=r"):rules.index("if __name__")]
    helper += (HISTORY / "business/lexical.py").read_text(encoding="utf8")
    if sha(helper.encode()) != scope["helper_sha256"]:
        raise ValueError("Source counting rules changed")
    files = {k.split("/", 1)[-1]: h for k, h in scope["shard"].items()}
    files.update({
        "bizpairs420/pairs.parquet": old["sha256"],
        "bizmore420/edit_size.parquet": old["inputs"]["size"],
        "bizsource420/pages.parquet": scope["facts"]["pages"]["sha256"],
        "bizsource420/sources.parquet": scope["facts"]["sources"]["sha256"],
        "febdays540/edits.parquet": calendar["tables"]["edits"]["sha256"],
        "febversions540/versions.parquet": changes["sha256"],
        "partitions/events/2025-01.parquet": scope["jan"],
        "runtime/duckdb-1.4.3-cp313-cp313-manylinux_2_26_x86_64.manylinux_2_28_x86_64.whl":
            "a2813f4635f4d6681cc3304020374c46aca82758c6740d7edbc237fe3aae2744",
    })
    meta = dict(files=files, receipts=RECEIPTS, decoder_source=scope["codec"],
                lexical_sha256=scope["helper_sha256"], february_events_upstream=scope["feb"],
                builder=sha(Path(__file__).read_bytes()))
    script = Path(__file__).with_name("read_pairs.py").read_text(encoding="utf8")
    body = f"ROOT={ROOT!r}\nFILES={files!r}\n" + decoder + helper + "\n" + script
    meta["probe_sha256"] = sha(body.encode())
    return body.encode(), meta


def checked(data):
    rows = data["rows"]
    if len(rows) != 1893 or len({r[1] for r in rows}) != len(rows):
        raise ValueError("Missing or duplicate revision")
    if sorted(rows, key=lambda r: (r[0], r[2], r[1])) != rows:
        raise ValueError("Unexpected ordering")
    counts = Counter()
    gap = Counter()
    for i, rev, ts, parent, state, *facts in rows:
        if datetime.fromisoformat(ts).isoformat() != ts or len(ts) != 19:
            raise ValueError("Expected UTC timestamp without offset")
        if state == "paired":
            if not all(type(n) is int and n >= 0 for n in facts[:2]):
                raise ValueError("Incomplete paired byte evidence")
        elif any(n is not None for n in facts):
            raise ValueError("Unverified pair contains values")
        counts[state] += 1
        if ts.startswith("2025-01-31"):
            gap[state] += 1
    if sum(gap.values()) != 31:
        raise ValueError("Unexpected gap coverage")
    data.update(counts=counts, jan31_counts=gap, requests_generated=False, production=False,
                timezone="UTC", order_by=["page_id", "ts", "rev"],
                rows_sha256=sha(json.dumps(rows, separators=(",", ":")).encode()))
    return data


def main():
    if DEST.exists():
        raise FileExistsError(DEST)
    body, meta = signed_source()
    command = (f"cd {ROOT} && env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 "
               "MKL_NUM_THREADS=1 nice -n 15 /data1/jgd/software/miniconda3/bin/python -B -I -")
    answer = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
                             "gpu04", command], input=body, stdout=subprocess.PIPE, check=True)
    data = checked(json.loads(answer.stdout))
    data["inputs"] = meta
    blob = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
    DEST.parent.mkdir(exist_ok=True)
    with DEST.open("xb") as f:
        f.write(blob)
    if DEST.read_bytes() != blob:
        raise IOError("Local output differs")
    print(json.dumps(dict(sha256=sha(blob), counts=data["counts"], jan31=data["jan31_counts"],
                          checks=data["checks"])))


if __name__ == "__main__":
    main()
