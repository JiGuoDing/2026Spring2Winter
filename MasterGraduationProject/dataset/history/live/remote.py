"""Two-host executor on the live input release. No installed or mutable services.

The expanded transport provides ordered batches. Only signed script/data bundles
and the deployment handshake change; no call is collapsed, reordered on a host
or automatically retried.
"""
from hashlib import sha256
import json
import subprocess

from expanded.remote import Pair as OrderedPair, HOSTS, MAX_BATCH
from unified.remote import HISTORY, ROOT, WHEEL, WHEEL_SHA, _close, _receive, _send


COMMON = (
    "live/remote_worker.py", "business/catalog/catalog.json", "business/catalog/contract.py",
    "results/filing_business_v1.json",
)
WIKI = (
    "live/backend.py", "live/reference.py", "live/graph.py", "live/roster.py", "live/daily.py",
    "expanded/wiki.py", "expanded/reference.py", "expanded/scopes.py",
    "unified/wiki.py", "unified/replay.py", "unified/generate.py", "unified/language.py",
    "business/reference.py", "business/extended/reference.py", "business/audience/reference.py",
    "business/relations/reference.py", "business/revisions/reference.py", "business/rolling/reference.py",
    "rolling_inputs/adapter.py", "rolling_inputs/build.py",
    "results/rolling_inputs_jan31/pairs.json", "results/bizpairs420.json", "results/febdays540.json",
    "results/febversions540.json", "results/febreplay540.json",
)
LIVE_FACTS = (
    "tokens.json.gz", "daily_cells.parquet", "daily_edit_size.parquet", "daily_manifest.json",
)
OBJECT_FACTS = (
    "objects_pages.parquet", "objects_traffic.parquet", "objects_edits.parquet", "objects_manifest.json",
)
FINANCE = (
    "live/finance.py", "expanded/sec.py", "unified/sec.py", "business/filings/reference.py",
    "results/filing_source_audit.json", "results/finance_portable_v1.json", "results/live_sources/finance.json",
)


def _names(host, catalog):
    if host not in HOSTS:
        raise ValueError("Unexpected host")
    domain = "wiki" if host == "gpu04" else "filings"
    entries = [item for item in catalog["entries"].values() if item["scope"] == domain]
    names = set(COMMON)
    names.update("business/" + item["sql_file"] for item in entries)
    if host == "gpu04":
        names.update(WIKI)
        # live.backend.Backend opens the 50k-page roster at initialization.
        # A partial input release must fail locally before creating any bundle.
        names.update("results/live_sources/" + name for name in (*LIVE_FACTS, *OBJECT_FACTS))
    else:
        names.update(FINANCE)
    return sorted(names)


def _payload(host):
    catalog = json.loads((HISTORY / "business/catalog/catalog.json").read_bytes())
    files = {name: (HISTORY / name).read_bytes() for name in _names(host, catalog)}
    if host == "gpu04":
        pins = json.loads(files["results/rolling_inputs_jan31/pairs.json"])["inputs"]
        checks = {"results/" + k + ".json": v for k, v in pins["receipts"].items()}
        checks["rolling_inputs/build.py"] = pins["builder"]
        if len(checks) != 4 or any(sha256(files[k]).hexdigest() != v for k, v in checks.items()):
            raise ValueError("Rolling-pair evidence mismatch")
    return files


class Pair(OrderedPair):
    """Use with Pair() as pair, then pair.batch([(tool,params,at,tenant,scope), ...])."""

    def _connect(self, host):
        files = _payload(host)
        manifest = {name: sha256(data).hexdigest() for name, data in files.items()}
        worker = files["live/remote_worker.py"]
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
        expected = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if (receipt["host"] != host or receipt["files"] != manifest or receipt["manifest_sha256"] != expected
                or receipt["directory"] != ROOT + "/live_20261228/" + expected
                or receipt["wheel_sha256"] != WHEEL_SHA or receipt["threads"] != 1):
            raise RuntimeError(f"Invalid {host} receipt")
        entries = json.loads(files["business/catalog/catalog.json"])["entries"]
        expected_tools = {k: v["sql_sha256"] for k, v in entries.items()
                          if k.startswith("filings/") == (host == "gpu05")}
        if receipt["sql_hashes"] != expected_tools:
            raise RuntimeError(f"Unexpected {host} SQL set")
        self._procs[host] = proc
        self.manifest[host] = receipt
