"""Replay an ordered list in batches, one in-order worker per independent data domain.

Workers run concurrently on separate hosts. Output order is the original request
order. The transport measures neither queueing nor production interarrival time.
"""
from contextlib import ExitStack
import hashlib
import json
import subprocess

from unified.remote import HISTORY, ROOT, WHEEL, WHEEL_SHA, _send, _receive, _close


HOSTS = ("gpu04", "gpu05")
MAX_BATCH = 64


def _payload(host):
    names = {"expanded/remote_worker.py", "business/catalog/catalog.json",
             "business/catalog/contract.py", "results/filing_business_v1.json"}
    catalog = json.loads((HISTORY / "business/catalog/catalog.json").read_bytes())
    scope = "wiki" if host == "gpu04" else "filings"
    for entry in catalog["entries"].values():
        if entry["scope"] == scope:
            names.add("business/" + entry["sql_file"])
    if host == "gpu04":
        names.update(("expanded/wiki.py", "expanded/scopes.py", "expanded/reference.py",
                      "unified/wiki.py", "results/febreplay540.json"))
        for pattern in ("expanded/wiki*.py", "expanded/ref*.py", "business/**/reference*.py"):
            names.update(p.relative_to(HISTORY).as_posix() for p in HISTORY.glob(pattern))
    elif host == "gpu05":
        names.update(("expanded/sec.py", "unified/sec.py", "business/filings/reference.py",
                      "results/filing_source_audit.json", "results/finance_portable_v1.json"))
    else:
        raise ValueError("Unexpected host")
    return {name: (HISTORY / name).read_bytes() for name in sorted(names)}


class Pair:
    """Single caller. The two SSH sessions close via EOF without a persistent service."""

    def __init__(self):
        self.manifest = {}
        self._procs = {}
        self._stack = ExitStack()
        self._seq = 0

    def _connect(self, host):
        files = _payload(host)
        manifest = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
        worker = files["expanded/remote_worker.py"]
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
                or receipt["directory"] != ROOT + "/expanded_20261228/" + expected
                or receipt["wheel_sha256"] != WHEEL_SHA or receipt["threads"] != 1):
            raise RuntimeError(f"Invalid {host} receipt")
        entries = json.loads(files["business/catalog/catalog.json"])["entries"]
        expected_tools = {k: v["sql_sha256"] for k, v in entries.items()
                          if k.startswith("filings/") == (host == "gpu05")}
        if receipt["sql_hashes"] != expected_tools:
            raise RuntimeError(f"Unexpected {host} SQL set")
        self._procs[host] = proc
        self.manifest[host] = receipt

    def __enter__(self):
        try:
            for host in HOSTS:
                self._connect(host)
            if len({m["files"]["business/catalog/catalog.json"] for m in self.manifest.values()}) != 1:
                raise RuntimeError("Catalog changed between host deployments")
            return self
        except BaseException:
            self._stack.close()
            raise

    def __exit__(self, *exc):
        self._stack.close()

    def batch(self, calls):
        """Each input is (tool, params, at, tenant, scope). No automatic retry."""
        calls = list(calls)
        for tool, params, at, tenant, scope in calls:
            host = "gpu05" if tool.startswith("filings/") else "gpu04"
            if tool not in self.manifest[host]["sql_hashes"]:
                raise ValueError(f"Unsupported tool: {tool}")
            if not isinstance(params, dict) or "portfolio" in params:
                raise ValueError("Pass the scope separately")
        results = []
        for start in range(0, len(calls), MAX_BATCH):
            chunk = calls[start:start + MAX_BATCH]
            first = self._seq + 1
            groups = {host: [] for host in HOSTS}
            for i, call in enumerate(chunk, first):
                host = "gpu05" if call[0].startswith("filings/") else "gpu04"
                groups[host].append([i, *call])
            self._seq += len(chunk)
            # Send both requests before reading either response. Each worker
            # handles its entire sub-sequence before replying.
            for host, group in groups.items():
                if group:
                    _send(self._procs[host], group)
            ordered = [None] * len(chunk)
            for host, group in groups.items():
                if not group:
                    continue
                reply = _receive(self._procs[host], host)
                if reply["host"] != host or reply["ids"] != [c[0] for c in group]:
                    raise RuntimeError("Out-of-order response: " + host)
                for i, item in zip(reply["ids"], reply["results"], strict=True):
                    ordered[i - first] = dict(item, host=host)
            results.extend(ordered)
        return results

    def execute(self, tool, params, at, tenant, scope="all"):
        return self.batch([(tool, params, at, tenant, scope)])[0]
