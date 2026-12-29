"""将 2026-12-29 的历史实验归档恢复到新目录。需要 Python 3.11+ 和 SSH。"""
import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import zipfile

ROOT = "/data1/jgd/workplace/agent_trace_dataset"
ARCHIVE = "repository_20261229"
CATALOG = "1239c205bc5fa8cb588d0d7d97b8e0175774bce265a617dd1e2b387045df3caf"
PILOT = "101f765a2b9e498564e319da686a56d316aca056fbc623b14d0290ab4645b6fb"
HOSTS = ("gpu04", "gpu05")
PROJECT = Path(__file__).resolve().parents[2]

# 对已在服务器按原路径存放的文件，仅打包到 SSH 输出流。服务器不落临时副本。
STREAM = """
import json, pathlib, sys, zipfile
root = pathlib.Path.cwd()
with zipfile.ZipFile(sys.stdout.buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as z:
    for name, record in json.load(sys.stdin).items():
        p = root / record["source"][2]
        if p.resolve() != p or root not in p.parents or not p.is_file() or p.stat().st_size != record["size"]:
            raise ValueError(name)
        z.write(p, name)
"""


def digest(path):
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fetch(host, name, cache, *, remote=None, expected=None, existing=None):
    require(host in HOSTS and Path(name).name == name, name)
    target = cache / (host + "_" + name)
    require(not target.is_symlink() and target.resolve() == target, str(target))
    if not target.exists():
        if existing is None:
            cmd = "cat -- " + shlex.quote(remote)
            data = b""
        else:
            cmd = "python3 -B -c " + shlex.quote(STREAM)
            data = json.dumps(existing).encode()
        ssh = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
               "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", host,
               "cd " + shlex.quote(ROOT) + " && " + cmd]
        # 下载中断时保留部分文件，重试时不会把它当作完整缓存。
        tmp = cache / (target.name + "." + os.urandom(6).hex() + ".part")
        with tmp.open("xb") as out:
            subprocess.run(ssh, input=data, stdout=out, check=True)
        if expected:
            require(digest(tmp) == expected, "传输摘要不一致 " + name)
        else:
            with zipfile.ZipFile(tmp) as z:
                require(sorted(z.namelist()) == sorted(existing), "历史文件集合不符 " + name)
        # 硬链接创建具有排他性，不覆盖同时下载的另一份文件。
        os.link(tmp, target)
        tmp.unlink()
    if expected:
        require(digest(target) == expected, "缓存摘要不符，请改用空缓存目录 " + str(target))
    return target


def retrieve(cache, host, mode, where, records, archives):
    if mode == "existing":
        return fetch(host, "existing.zip", cache, existing=records)
    if mode == "pilot":
        return fetch(host, where, cache, remote=f"{ARCHIVE}/pilot/{where}", expected=PILOT)
    name = where.rsplit("/", 1)[-1]
    item = archives[name]
    require(mode == "zip" and item["host"] == host and where == f"{ARCHIVE}/archives/{name}", name)
    return fetch(host, name, cache, remote=where, expected=item["sha256"])


def restore(cache, out, prefixes):
    require(not out.exists(), "恢复目录必须是新路径 " + str(out))
    require(not cache.is_relative_to(out) and not out.is_relative_to(cache), "缓存与恢复目录应相互独立")
    for p in (cache, out):
        require(not p.is_relative_to(PROJECT.parent), "请在共享仓库外操作 " + str(p))
    cache.mkdir(parents=True, exist_ok=True)
    host = "gpu05" if (cache / "gpu05_catalog.json").is_file() else "gpu04"
    catalog = json.loads(fetch(host, "catalog.json", cache,
                             remote=ARCHIVE + "/archives/catalog.json", expected=CATALOG).read_bytes())
    groups = collections.defaultdict(dict)
    for path, meta in catalog["files"].items():
        host, mode, where = meta["source"]
        groups[host, mode, "" if mode == "existing" else where][path] = meta
    chosen = {p for p in catalog["files"] if not prefixes or any(
        p == prefix or p.startswith(prefix.rstrip("/") + "/") for prefix in prefixes)}
    for prefix in prefixes:
        require(any(p == prefix or p.startswith(prefix.rstrip("/") + "/") for p in chosen), prefix)
    require(chosen, "未匹配任何文件")
    out.mkdir(parents=True, exist_ok=False)
    total = 0
    done = set()
    for (host, mode, where), records in sorted(groups.items()):
        selected = chosen.intersection(records)
        if not selected:
            continue
        bundle = retrieve(cache, host, mode, where, records, catalog["archives"])
        with zipfile.ZipFile(bundle) as z:
            require(sorted(z.namelist()) == sorted(records), "包内路径与清单不符 " + bundle.name)
            for name in sorted(selected):
                dest = out / name
                require(not re.search(r"[:\\]", name) and dest.resolve() == dest
                        and dest.is_relative_to(out) and ".." not in dest.parts, name)
                meta = records[name]
                require(z.getinfo(name).file_size == meta["size"], name)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(name) as src, dest.open("xb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
                require(dest.stat().st_size == meta["size"] and digest(dest) == meta["sha256"], name)
                total += meta["size"]
                done.add(name)
        print(host, bundle.name, len(selected), flush=True)
    require(done == chosen, "恢复不完整")
    print(f"已核验 {len(done)} 个文件，共 {total} 字节。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True, help="仓库外的压缩包缓存目录")
    parser.add_argument("--out", type=Path, required=True, help="仓库外未占用的恢复路径")
    parser.add_argument("--prefix", action="append", default=[], help="项目相对路径，可多次指定，默认全部")
    args = parser.parse_args()
    restore(args.cache.resolve(), args.out.resolve(), args.prefix)
