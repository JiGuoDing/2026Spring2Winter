"""Receive one content-addressed chained release. The earlier verified runtime stays read-only."""
from datetime import datetime, date
from hashlib import sha256
import json
import os
from pathlib import Path
import pwd
import shutil
import socket
import sys
import zipfile


SEC_BASE = "28cb93fcd2f9bdf1b43eb892ec9c32d34aaaa27955dc69a52b8dd922ee99a2c1"


def wire(value):
    if isinstance(value, datetime):
        return value.isoformat() + ("Z" if value.tzinfo is None else "")
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError("Unsupported response type: " + type(value).__name__)


def reply(**data):
    print(json.dumps(data, default=wire, separators=(",", ":"), allow_nan=False), file=channel, flush=True)


def check(path, sha):
    if path.resolve() != path or not path.is_file() or sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f"Unexpected storage object: {path}")


def publish(path, blob, sha):
    if sha256(blob).hexdigest() != sha or path.resolve() != path:
        raise ValueError(f"Invalid transfer: {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
    check(path, sha)


def deploy(root, meta):
    files = meta["files"]
    manifest = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    key = sha256(manifest).hexdigest()
    folder = root / "scale_20261228" / key
    if folder.resolve() != folder:
        raise RuntimeError("Unexpected target link")
    wanted = []
    for name, sha in files.items():
        path = folder / name
        if not path.resolve().is_relative_to(folder) or path.resolve() != path:
            raise RuntimeError("Invalid file location")
        if path.exists():
            check(path, sha)
        else:
            wanted.append(name)
    reply(wanted=wanted)
    for name in wanted:
        blob = sys.stdin.buffer.read(meta["sizes"][name])
        publish(folder / name, blob, files[name])
    publish(folder / "MANIFEST.json", manifest, key)
    return folder


def verify_runtime(base, meta):
    wheel = base / "runtime" / meta["wheel"]
    check(wheel, meta["wheel_sha256"])
    runtime = base / "runtime/python313"
    with zipfile.ZipFile(wheel) as source:
        for item in source.infolist():
            if not item.is_dir():
                check(runtime / item.filename, sha256(source.read(item)).hexdigest())
    return runtime


def serve():
    host = socket.gethostname()
    root = Path.cwd()
    inp = sys.stdin.buffer
    meta = json.loads(inp.readline())
    if (host not in ("gpu04", "gpu05") or host != meta["host"] or pwd.getpwuid(os.getuid()).pw_name != "jgd"
            or str(root) != "/data1/jgd/workplace/agent_trace_dataset/phase2_20261225"
            or root.stat().st_uid != os.getuid() or shutil.disk_usage(root).free < 500_000_000):
        raise RuntimeError("Unexpected host, account, path or disk space")
    os.umask(0o077)
    base = root
    if host == "gpu05":
        base = root / "unified_20261228" / SEC_BASE
        check(base / "MANIFEST.json", SEC_BASE)
    runtime = verify_runtime(base, meta)
    folder = deploy(root, meta)
    sys.path[:0] = [str(runtime), str(folder)]
    import duckdb
    if duckdb.__version__ != "1.4.3" or not Path(duckdb.__file__).resolve().is_relative_to(runtime):
        raise RuntimeError("Unexpected DuckDB runtime")
    if host == "gpu04":
        from scale.wiki import Backend
        source = root
        backend = Backend(root=root)
    else:
        from scale.finance import Backend
        source = base / "business/filings/portable_staging"
        backend = Backend(portable_dir=source)
    try:
        if backend.db.execute("SELECT current_setting('threads')").fetchone()[0] != 1:
            raise RuntimeError("Unexpected thread count")
        reply(host=host, directory=str(folder), files=meta["files"], manifest_sha256=folder.name,
              runtime=str(runtime), source_directory=str(source), source_hashes=backend.source_hashes,
              sql_hashes=backend.sql_hashes, python=sys.version.split()[0], duckdb=duckdb.__version__,
              wheel_sha256=meta["wheel_sha256"], threads=1)
        last = 0
        for line in inp:
            ids, results = [], []
            for seq, tool, params, at, tenant, scope in json.loads(line):
                if seq <= last:
                    raise RuntimeError("Sequence not increasing")
                last = seq
                ids.append(seq)
                params = dict(params)
                target = params.pop("_after_ranking",None)
                if host == "gpu04":
                    result = backend.execute(tool, params, at, tenant, scope)
                else:
                    result = backend.execute(tool, dict(params, portfolio=scope), at, tenant)
                if target:
                    if not result["verified"] or result["status"] not in ("denied","ok","empty"):
                        raise ValueError("Unverified root")
                    detail = None
                    if result["rows"]:
                        if host == "gpu04":
                            if tool!="growth_top" or target not in ("wiki_calendar","wiki_contribution","wiki_edits",
                                                                    "wiki_streak","wiki_edit_overlap"):
                                raise ValueError("Unknown page consumer")
                            detail = backend.execute(target,params,at,tenant,scope,prior=result)
                        else:
                            if tool!="filings/working_capital" or target not in (
                                "filings/balance_for_reports","filings/citations_for_reports",
                                "filings/liquidity_for_reports","filings/capital_change_for_reports"):
                                raise ValueError("Unknown report consumer")
                            reports = [row[:2] for row in result["rows"]]
                            detail = backend.execute(target,dict(portfolio=scope,reports=reports),at,tenant)
                        if not detail["verified"] or detail["snapshot"]!=result["snapshot"]:
                            raise ValueError("Inconsistent follow-up")
                    result = dict(result,detail=detail)
                results.append(result)
            reply(host=host, ids=ids, results=results)
    finally:
        backend.close()


if __name__ == "__main__":
    # Reserve the SSH data pipe for protocol frames, including during native SQL execution.
    channel = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    serve()
