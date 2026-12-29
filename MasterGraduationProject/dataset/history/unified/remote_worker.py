"""Per-SSH-session worker. stdin carries a signed-file handshake, then ordered JSON calls."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import socket
import sys
import zipfile


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def reply(**data):
    print(json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False), flush=True)


def checked(path, expected):
    if path.is_symlink() or not path.is_file() or digest(path.read_bytes()) != expected:
        raise ValueError(f"Digest mismatch: {path}")


def publish(path, blob, expected):
    if digest(blob) != expected:
        raise ValueError(f"Invalid transfer: {path}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.resolve() != path:
            raise ValueError(f"Path changed: {path}")
        with path.open("xb") as stream:
            stream.write(blob)
            stream.flush()
            os.fsync(stream.fileno())
    checked(path, expected)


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
    files = meta["files"]
    manifest = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    folder = root / "unified_20261228" / digest(manifest)
    if folder.resolve() != folder:
        raise RuntimeError("Unexpected link at target")
    wanted = []
    for name, sha in files.items():
        path = folder / name
        if not path.resolve().is_relative_to(folder) or path.resolve() != path:
            raise RuntimeError("Invalid relative path")
        if path.exists():
            checked(path, sha)
        else:
            wanted.append(name)
    reply(wanted=wanted)
    for name in wanted:
        size = meta["sizes"][name]
        publish(folder / name, inp.read(size), files[name])
    # The signed release wheel is shared on gpu04. On gpu05 only the local
    # content-addressed copy is used. No package manager or environment writes.
    runtime = (root if host == "gpu04" else folder) / "runtime"
    wheel = runtime / meta["wheel"]
    checked(wheel, meta["wheel_sha256"])
    python_path = runtime / "python313"
    with zipfile.ZipFile(wheel) as z:
        for member in z.infolist():
            if member.is_dir():
                continue
            dest = python_path / member.filename
            if not dest.resolve().is_relative_to(python_path) or dest.resolve() != dest:
                raise ValueError("Wheel path escape")
            blob = z.read(member)
            if host == "gpu04":
                checked(dest, digest(blob))
            else:
                publish(dest, blob, digest(blob))
    publish(folder / "MANIFEST.json", manifest, digest(manifest))
    sys.path[:0] = [str(python_path), str(folder)]
    import duckdb
    if duckdb.__version__ != "1.4.3" or not Path(duckdb.__file__).resolve().is_relative_to(python_path):
        raise RuntimeError("Unexpected DuckDB")
    if host == "gpu04":
        from unified.wiki import Backend
        backend = Backend(root=root)
    else:
        from unified.sec import Backend
        backend = Backend(portable_dir=folder / "business/filings/portable_staging")
    try:
        if backend.db.execute("SELECT current_setting('threads')").fetchone()[0] != 1:
            raise RuntimeError("Unexpected thread count")
        reply(host=host, directory=str(folder), files=files, manifest_sha256=digest(manifest),
              source_hashes=backend.source_hashes, sql_hashes=backend.sql_hashes,
              python=sys.version.split()[0], duckdb=duckdb.__version__, wheel_sha256=meta["wheel_sha256"],
              threads=1)
        last = 0
        for line in inp:
            seq, tool, params, at, tenant = json.loads(line)
            if seq <= last:
                raise RuntimeError("Sequence not increasing")
            last = seq
            result = backend.execute(tool, params, at, tenant)
            reply(seq=seq, host=host, result=result)
    finally:
        backend.close()


if __name__ == "__main__":
    serve()
