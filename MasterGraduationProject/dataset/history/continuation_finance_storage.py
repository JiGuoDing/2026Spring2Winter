"""Archive a single additive finance check and the v14 offline audit, not a release.

--plan is local and read-only. --publish adds missing copies only. With no
argument, check both previously archived copies and the local record.
"""
import argparse
import json
import re
import subprocess
import time
from hashlib import sha256

from base import D, P, R, sha
from land import ROOT, remote, send

TAG = "continuation_finance29"
OUT = R / "continuation_finance_storage.json"
HOSTS = ("gpu04", "gpu05")
FINANCE = D / "continuation/finance"
REPORT = R / "continuation_finance"
AUDIT = R / "close_workload_v14.json"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def material():
    summary = json.loads((REPORT / "summary.json").read_bytes())
    checks = json.loads(AUDIT.read_bytes())
    require(checks["status"] == "development_offline_checks_passed" and not checks["formal_release"]
            and checks["catalog"]["business_sql"] == 109 and checks["catalog"]["executed_v5"] == 74,
            "unexpected workload check")
    require(summary["source_requests"] == checks["workload"]["checked_requests"] == 50101
            and summary["candidate_parents"] == 2346 and summary["covered"] == 1137
            and summary["verified_continuations"] == 1086 and summary["parent_status"]["denied"] == 51,
            "unexpected continuation evidence")
    pins = checks["inputs"]
    require(pins["results/scale_feb_v5/manifest.json"] == summary["source_manifest_sha256"]
            and pins["results/scale_feb_v5/dual/trace.jsonl.gz"] == summary["trace_sha256"], "source mismatch")
    for name, digest in pins.items():
        source = D / name
        require(source.resolve().is_relative_to(D) and sha(source) == digest, "workload evidence changed")
    code = ("__init__.py", "__main__.py", "capital_retention.sql")
    require(set(summary["code"]) == set(code) and
            all(sha(FINANCE / name) == summary["code"][name] for name in code)
            and summary["sql_sha256"] == summary["code"]["capital_retention.sql"]
            and summary["files"] == {"checks.jsonl.gz": sha(REPORT / "checks.jsonl.gz")}, "finance drift")
    paths = [FINANCE / name for name in (*code, "README.md", "test_finance.py")]
    paths += [REPORT / "summary.json", REPORT / "checks.jsonl.gz",
              D / "close_workload.py", D / "test_close_workload.py", AUDIT]
    require(all(p.is_file() and p.resolve() == p for p in paths), "expected ordinary files")
    return {TAG + "/" + p.relative_to(D).as_posix(): p for p in paths}


def inspect_host(host, command):
    code = """import hashlib,json,os,pwd,shutil,socket,sys
from pathlib import Path
root=Path(%r)
folder=root/%r
assert __debug__ and socket.gethostname()==%r and pwd.getpwuid(os.getuid()).pw_name=='jgd'
assert root.resolve()==root and root.stat().st_uid==os.getuid() and folder.resolve()==folder
""" % (ROOT, TAG, host)
    result = remote(host, "nice -n 15 python3 -I -B -", input=(code + command).encode(),
                    stdout=subprocess.PIPE, timeout=90)
    return json.loads(result.stdout)


def ready(host, size):
    free = inspect_host(host, """
assert not folder.exists() and not folder.is_symlink()
assert not list(root.glob('UPLOAD_SHA256_*_continuation_finance29.txt'))
for name in ['AUDIT_LOG.md','INDEX.md']:
    p=root.parent/name
    assert p.resolve()==p and p.is_file() and p.stat().st_uid==os.getuid()
print(json.dumps(shutil.disk_usage(root).free))
""")
    require(free > 10**12 + size, "insufficient free space")
    print(host, "preflight free bytes", free, flush=True)


def readback(host, ack, hashes, total):
    require(ack["host"] == host and ack["hashes"] == hashes and ack["files"] == len(hashes)
            and ack["bytes"] == total and re.fullmatch(
                r"phase2_20261225/UPLOAD_SHA256_[0-9]{8}_continuation_finance29\.txt", ack["manifest"]),
            "receipt differs")
    expected = "".join(v + "  " + k + "\n" for k, v in sorted(hashes.items())).encode()
    info = inspect_host(host, """
manifest=root.parent/%r
assert manifest.resolve()==manifest and manifest.parent==root
assert folder.is_dir() and folder.stat().st_uid==os.getuid()
files={}
for p in folder.rglob('*'):
    assert p.resolve()==p and p.stat().st_uid==os.getuid()
    if p.is_dir(): continue
    assert p.is_file()
    files[p.relative_to(root.parent).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
print(json.dumps(dict(hashes=files,manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest())))
""" % ack["manifest"])
    require(info["manifest_sha256"] == sha256(expected).hexdigest() and info["hashes"] == hashes,
            "remote contents differ")
    return dict(receipt=ack, manifest_sha256=info["manifest_sha256"])


def archive(plan=False, publish=False):
    require(__debug__, "use Python without -O")
    files = material()
    size = sum(p.stat().st_size for p in files.values())
    require(len(files) == 10 and 0 < size < 1024**2, "unexpected archive size")
    hashes = {"phase2_20261225/" + k: sha(p) for k, p in files.items()}
    print(TAG, "per host", len(files), "files", size, "bytes", flush=True)
    if plan:
        return
    logs = {host: P / "logs" / (host + "_" + TAG + ".json") for host in HOSTS}
    missing = [host for host in HOSTS if not logs[host].exists()]
    if missing:
        require(publish and not OUT.exists(), "receipt absent; no upload in verify mode")
        for host in missing:
            require(not logs[host].is_symlink(), "local receipt is a link")
            ready(host, size)
    result = {}
    for host in HOSTS:
        mark = logs[host]
        if host in missing:
            require(not mark.exists() and not OUT.exists(), "another publisher")
            send(host, TAG, files)
            time.sleep(0.5)
        result[host] = readback(host, json.loads(mark.read_bytes()), hashes, size)
    require(all(sha(v) == hashes["phase2_20261225/" + k] for k, v in files.items()), "local inputs changed")
    if publish and not OUT.exists():
        with OUT.open("x", encoding="utf8", newline="\n") as f:
            json.dump(result, f, sort_keys=True, indent=2)
            f.write("\n")
    require(json.loads(OUT.read_bytes()) == result, "storage receipt mismatch")
    print("Both copies and manifests verified", sha(OUT))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--plan", action="store_true")
    options.add_argument("--publish", action="store_true")
    archive(**vars(parser.parse_args()))
