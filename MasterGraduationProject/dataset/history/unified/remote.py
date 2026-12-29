"""Synchronous two-host executor for one ordered stream.

Start once with `with Pair() as pair:`. Record pair.manifest and call
pair.execute(tool, params, at, tenant) for each item in the frozen order.
SSH is not retried during a query. A reconnect can reuse the immutable files.
"""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import subprocess

HISTORY = Path(__file__).resolve().parents[1]
ROOT = "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
WHEEL = "duckdb-1.4.3-cp313-cp313-manylinux_2_26_x86_64.manylinux_2_28_x86_64.whl"
WHEEL_SHA = "a2813f4635f4d6681cc3304020374c46aca82758c6740d7edbc237fe3aae2744"


def _payload(host):
    names = ["unified/remote_worker.py", "results/filing_business_v1.json"]
    if host == "gpu04":
        names.extend(["unified/wiki.py", "results/febreplay540.json"])
        names.extend("business/" + n + ".sql" for n in
                     ("growth_top", "rank_then_check", "check_then_rank", "long_uncited", "ref_distribution"))
    else:
        names.extend(["unified/sec.py", "business/filings/reference.py", "results/filing_source_audit.json",
                      "results/finance_portable_v1.json"])
        names.extend("business/filings/" + n + ".sql" for n in
                     ("asset_changes", "current_share", "latest_report", "period_coverage",
                      "publication_batches", "question_versions", "ranked_evidence", "working_capital"))
        names.extend("business/filings/portable_staging/" + n + ".parquet" for n in
                     ("amendment", "fact", "filing", "numeric_fact", "question_ref"))
    files = {name: (HISTORY / name).read_bytes() for name in names}
    if host == "gpu05":
        wheel = (HISTORY / "private" / WHEEL).read_bytes()
        if hashlib.sha256(wheel).hexdigest() != WHEEL_SHA:
            raise ValueError("Unrecognized wheel")
        files["runtime/" + WHEEL] = wheel
    return files


def _send(proc, payload):
    proc.stdin.write(json.dumps(payload, separators=(",", ":"), allow_nan=False).encode() + b"\n")
    proc.stdin.flush()


def _receive(proc, host):
    line = proc.stdout.readline()
    if not line:
        raise RuntimeError(f"{host} worker disconnected, inspect SSH stderr before resuming")
    return json.loads(line)


def _close(proc):
    try:
        proc.stdin.close()  # Remote worker closes its own read-only DuckDB on EOF.
    except BrokenPipeError:
        pass
    try:
        code = proc.wait(timeout=20)
        if code:
            raise RuntimeError(f"SSH worker exited with status {code}")
    finally:
        proc.stdout.close()


class Pair:
    def __init__(self):
        self.manifest = {}
        self._procs = {}
        self._stack = ExitStack()
        self._seq = 0

    def _connect(self, host):
        files = _payload(host)
        manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        worker = files["unified/remote_worker.py"]
        command = (f"cd {ROOT} && exec nice -n 15 env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 "
                   "OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python "
                   f"-B -I -u -c 'import sys;exec(sys.stdin.buffer.read({len(worker)}))'")
        proc = subprocess.Popen(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=12",
                                 "-o", "ServerAliveInterval=12", "-o", "ServerAliveCountMax=3", host, command],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._stack.callback(_close, proc)
        proc.stdin.write(worker)
        _send(proc, dict(host=host, files=manifest, sizes={n: len(b) for n, b in files.items()},
                         wheel=WHEEL, wheel_sha256=WHEEL_SHA))
        for name in _receive(proc, host)["wanted"]:
            proc.stdin.write(files[name])
        proc.stdin.flush()
        receipt = _receive(proc, host)
        expected = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if (receipt["host"] != host or receipt["files"] != manifest or receipt["manifest_sha256"] != expected
                or receipt["directory"] != ROOT + "/unified_20261228/" + expected):
            raise RuntimeError(f"Invalid {host} receipt")
        self._procs[host] = proc
        self.manifest[host] = receipt

    def __enter__(self):
        try:
            for host in ("gpu04", "gpu05"):
                self._connect(host)
            return self
        except BaseException:
            self._stack.close()
            raise

    def __exit__(self, *exc):
        self._stack.close()

    def execute(self, tool, params, at, tenant):
        host = "gpu05" if tool.startswith("filings/") else "gpu04"
        if tool not in self.manifest[host]["sql_hashes"]:
            raise ValueError(f"Unsupported tool: {tool}")
        self._seq += 1
        proc = self._procs[host]
        _send(proc, [self._seq, tool, params, at, tenant])
        reply = _receive(proc, host)
        if reply["seq"] != self._seq or reply["host"] != host:
            raise RuntimeError("Out-of-order response")
        return dict(reply["result"], host=host)
