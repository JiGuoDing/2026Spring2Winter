"""Append one January repair batch and independently read it back. No local writes."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys


ROOT = Path("/data1/jgd/workplace/agent_trace_dataset/phase2_20261225")
AREA = "jan_repair29"
NAMES = ("blocks.bin", "index.json", "records.json")
MAX_PACKET = 128 << 20  # Headroom for metadata in addition to a 64 MiB block bundle.


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _identity(host, key):
    _require(host in ("gpu04", "gpu05") and isinstance(key, str)
             and re.fullmatch(r"j29_[0-9]{4}", key), "Invalid host or batch key")


def _regular(path):
    attrs = path.lstat()
    _require(stat.S_ISREG(attrs.st_mode), "Expected a regular file: " + path.name)
    return attrs


def _pin(path):
    size = _regular(path).st_size
    h = sha256()
    seen = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            seen += len(chunk)
    _require(seen == size, "File size changed: " + path.name)
    return [size, h.hexdigest()]


def _manifest_bytes(key, spec):
    prefix = f"{ROOT.name}/{AREA}/{key}/"
    return "".join(f"{spec[name][1]}  {prefix}{name}\n" for name in NAMES).encode("ascii")


def _receipt(info, manifest):
    key, spec = info["key"], info["files"]
    prefix = f"{ROOT.name}/UPLOAD_SHA256_"
    label = f"{AREA}_{key}"
    _require(isinstance(manifest, str) and re.fullmatch(
        re.escape(prefix) + r"[0-9]{8}_" + re.escape(label) + r"(?:_r[1-9][0-9]*)?\.txt", manifest),
        "Invalid manifest name")
    return dict(host=info["host"], key=key, hashes={name: spec[name][1] for name in NAMES},
                bytes=sum(spec[name][0] for name in NAMES), manifest=manifest,
                manifest_sha256=sha256(_manifest_bytes(key, spec)).hexdigest())


def _rename_new(stage, destination):
    """Linux renameat2 also refuses to replace an existing empty directory."""
    if os.name == "nt":  # The offline tests run on Windows, where rename is exclusive.
        stage.rename(destination)
        return
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(destination), 1):
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(destination))


def _sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _packet(info, source):
    """Validate the entire transfer before creating any staging paths."""
    _identity(info["host"], info["key"])
    spec = info["files"]
    _require(isinstance(spec, dict) and set(spec) == set(NAMES)
             and type(info["check"]) is bool, "Invalid packet")
    packet = {}
    total = 0
    for name in NAMES:
        size, digest = spec[name]
        _require(type(size) is int and size >= 0 and re.fullmatch("[0-9a-f]{64}", digest),
                 "Invalid file metadata")
        total += size
        _require(total <= MAX_PACKET, "Oversized packet")
        if not info["check"]:
            data = source.read(size)
            _require(len(data) == size and sha256(data).hexdigest() == digest,
                     "Truncated or inconsistent packet: " + name)
            packet[name] = data
    _require(not source.read(1), "Trailing packet data")
    return packet


def _directory(path):
    _require(stat.S_ISDIR(path.lstat().st_mode) and path.resolve() == path,
             "Unsafe directory: " + path.name)


def _validate(folder, spec):
    _directory(folder)
    _require({p.name for p in folder.iterdir()} == set(NAMES), "Unexpected batch contents")
    for name in NAMES:
        _require(_pin(folder / name) == spec[name], "Stored file mismatch: " + name)


def _publish(base, info, data):
    key, spec = info["key"], info["files"]
    dest = base / key
    tag = sha256(_manifest_bytes(key, spec)).hexdigest()
    stage = base / f".pending_{key}_{tag}"
    _require(set(base.glob(f".pending_{key}_*")) <= {stage}, "Conflicting staged batch")
    stage.mkdir(exist_ok=True)
    _directory(stage)
    _require({p.name for p in stage.iterdir()} <= set(NAMES), "Unexpected staging file")
    for name in NAMES:
        path, blob = stage / name, data[name]
        exists = os.path.lexists(path)
        offset = 0
        if exists:
            attrs = _regular(path)
            offset = attrs.st_size
            _require(attrs.st_nlink == 1 and offset <= len(blob)
                     and _pin(path)[1] == sha256(memoryview(blob)[:offset]).hexdigest(),
                     "Inconsistent staged prefix: " + name)
        # Only a verified, unpublished prefix may be extended after interruption.
        with path.open("ab" if exists else "xb") as out:
            out.write(memoryview(blob)[offset:])
            out.flush()
            os.fsync(out.fileno())
    _validate(stage, spec)
    _sync_dir(stage)
    _rename_new(stage, dest)
    _sync_dir(base)


def _logged(path, token):
    """Most receipts are at the tail of the shared append-only audit logs."""
    if not os.path.lexists(path):
        return False
    pos = _regular(path).st_size
    suffix = b""
    with path.open("rb") as log:
        while pos:
            count = min(pos, 65536)
            pos -= count
            log.seek(pos)
            chunk = log.read(count) + suffix
            if token in chunk:
                return True
            suffix = chunk[:len(token)]
    return False


def _proof(root, info, audit):
    """Use a fresh label only if an interruption left an incomplete audit record."""
    key = info["key"]
    label = f"{AREA}_{key}"
    expected = _manifest_bytes(key, info["files"])
    proofs = []
    occupied = set()
    for path in root.glob(f"UPLOAD_SHA256_????????_{label}*.txt"):
        relative = path.relative_to(root.parent).as_posix()
        ack = _receipt(info, relative)
        occupied.add(path.stem.split("_", 3)[3])
        _require(_regular(path).st_size <= len(expected), "Oversized audit manifest")
        raw = path.read_bytes()
        _require(expected.startswith(raw), "Conflicting audit manifest")
        if (raw == expected
                and _logged(root.parent / "AUDIT_LOG.md", ("回查清单为 " + relative + "。").encode())
                and _logged(root.parent / "INDEX.md", ("](" + relative + ")").encode())):
            proofs.append(ack)
    _require(len(proofs) <= 1, "Ambiguous audit manifests")
    if proofs:
        return proofs[0]
    _require(not info["check"], "Missing complete audit receipt")
    attempt = label
    i = 0
    while attempt in occupied:
        i += 1
        attempt = label + "_r" + str(i)
    files = [root / AREA / key / name for name in NAMES]
    signed = audit.record(attempt, files, "一月正文补证的公开原始压缩块、记录和索引",
                          "追加独立补证批次，保留旧版数据与签收")
    ack = _proof(root, dict(info, check=True), audit)
    _require(signed["manifest"] == ack["manifest"] and signed["bytes"] == ack["bytes"],
             "Inconsistent node audit")
    return ack


def _process(root, info, packet, audit):
    """Caller holds a lock on the parent. Readback never invokes a writer."""
    base = root / AREA
    _directory(base)
    target = base / info["key"]
    if not os.path.lexists(target):
        _require(not info["check"], "No published batch")
        _require(not any(root.glob(f"UPLOAD_SHA256_????????_{AREA}_{info['key']}*.txt")),
                 "Existing manifest without its batch")
        _publish(base, info, packet)
    _validate(target, info["files"])
    return _proof(root, info, audit)


def _remote():
    """Run on the specified archive host using the existing pinned control module."""
    import fcntl
    import pwd
    import socket
    import types
    source = sys.stdin.buffer
    info = json.loads(source.readline(4096))
    _identity(info["host"], info["key"])
    _require(__debug__ and socket.gethostname().split(".")[0] == info["host"]
             and pwd.getpwuid(os.getuid()).pw_name == "jgd", "Wrong receiving host or account")
    control = ROOT / "control"
    _require(Path.cwd() == control and control.resolve() == control
             and ROOT.stat().st_uid == os.getuid(), "Wrong receiving directory")
    script = control / "node_audit.py"
    _regular(script)
    code = script.read_bytes()
    _require(sha256(code).hexdigest() == info["audit"], "Changed node_audit.py")
    audit = types.ModuleType("node_audit")
    exec(compile(code, str(script), "exec"), audit.__dict__)
    _require(audit.ROOT == ROOT and audit.BASE == ROOT.parent, "Wrong audit root")
    packet = _packet(info, source)
    base = ROOT / AREA
    if not info["check"]:
        audit.preflight()
        os.umask(0o077)
        base.mkdir(exist_ok=True)
    _directory(base)
    _require(base.stat().st_uid == os.getuid(), "Unowned storage directory")
    fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH if info["check"] else fcntl.LOCK_EX)
        ack = _process(ROOT, info, packet, audit)
    finally:
        os.close(fd)
    print(json.dumps(ack), flush=True)


def _call(info, files):
    code = Path(__file__).read_bytes() + b"\n_remote()\n"
    command = (f"cd {ROOT.as_posix()}/control && nice -n 15 python3 -I -B -u -c "
               f"'import sys;exec(sys.stdin.buffer.read({len(code)}))'")
    args = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=10", "-o", "ServerAliveCountMax=2",
            "-o", "ControlPath=none", info["host"], command]
    wire = bytearray(code)
    wire.extend(json.dumps(info, separators=(",", ":")).encode() + b"\n")
    if not info["check"]:
        for name in NAMES:
            data = files[name].read_bytes()
            _require([len(data), sha256(data).hexdigest()] == info["files"][name],
                     "Local input changed: " + name)
            wire.extend(data)
    result = subprocess.run(args, input=wire, stdout=subprocess.PIPE, check=True,
                            timeout=60 if info["check"] else 150)
    receipt = json.loads(result.stdout)
    _require(receipt == _receipt(info, receipt["manifest"]), "Invalid storage receipt")
    return receipt


def store_batch(host: str, key: str, files: dict[str, Path]) -> dict:
    """Append or verify one immutable batch. A retry must use the same host, key and bytes."""
    _identity(host, key)
    _require(isinstance(files, dict) and set(files) == set(NAMES)
             and all(isinstance(p, Path) for p in files.values()), "Invalid file mapping")
    files = files.copy()
    _require(sum(_regular(p).st_size for p in files.values()) <= MAX_PACKET, "Oversized batch")
    spec = {name: _pin(files[name]) for name in NAMES}
    info = dict(host=host, key=key, files=spec, check=False,
                audit=_pin(Path(__file__).with_name("node_audit.py"))[1])
    try:
        first = _call(info, files)
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.returncode != 255:
            raise
        # The SSH reply may have been lost after commit. Never issue a second write here.
        first = None
    confirmed = _call(dict(info, check=True), files)
    _require(first is None or first == confirmed, "Independent readback disagrees")
    _require(all(_pin(files[n]) == spec[n] for n in NAMES), "Local file changed during transfer")
    return confirmed
