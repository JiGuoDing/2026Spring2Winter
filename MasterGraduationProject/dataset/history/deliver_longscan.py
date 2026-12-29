"""Deliver the longscan catalog and three evidence directories from dataset/history.

--dry-run checks local files only. --publish creates a missing release.
An existing receipt is always verified read-only on both hosts.
"""
import argparse
import json
from pathlib import Path

from chain.distribute import _check_receipts, _read, _require
from deliver_continuity import _declared, _file
from deliver_policies import _sources
from deliver_relations import UPSTREAM as POLICY, _upstream as policy_files
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "longscan"
UPSTREAM = RESULTS / "relations_distribution.json"
CATALOG = RESULTS / "longscan_catalog.json"
TARGET = RESULTS / "longscan_distribution.json"
AUDITS = {
    "gpu04": (RESULTS / "longscan_web", RESULTS / "longscan_trend"),
    "gpu05": (RESULTS / "longscan_reports",),
}


def _upstream():
    """Follow the existing receipt chain without adding earlier files to this release."""
    parent = _read(_file(UPSTREAM))
    index = parent["index"]
    _require(index["version"] == 8 and set(index["files"]) == set(HOSTS), "Wrong relations release")
    _check_receipts(index, parent["receipts"])
    older = policy_files()
    key = POLICY.relative_to(HISTORY).as_posix()
    pin = [POLICY.stat().st_size, digest(POLICY)]
    _require(all(index["files"][h].get(key) == pin for h in HOSTS), "Changed policy receipt")
    return (*index["files"].values(), *older.values())


def _inputs(records, upstream):
    # Referenced inputs are verified locally, never included through this list.
    _declared(HISTORY, records)
    for name, sha in records.items():
        for group in upstream:
            if name in group:
                _require(group[name][1] == sha, "Input disagrees with a previous receipt: " + name)


def _catalog(upstream):
    catalog = _read(_file(CATALOG))
    paths = catalog["paths"]
    _require(catalog["count"] == 50_101 and isinstance(paths, dict) and paths
             and all(name.strip() for name in paths), "Invalid request count or path catalog")
    _inputs(catalog["inputs"], upstream)


def _audit(folder, upstream):
    manifest = _file(folder / "manifest.json")
    evidence = _read(manifest)
    _inputs(evidence["inputs"], upstream)
    records = evidence["files"]
    _require("manifest.json" not in records, "Self-referencing audit: " + folder.name)
    members = _declared(folder, records)
    # Compare names exactly, including nested files and any unexpected logs.
    actual = set()
    for path in folder.rglob("*"):
        _require(path.resolve() == path, "Linked audit entry: " + str(path))
        if not path.is_dir() and path != manifest:
            actual.add(_file(path).relative_to(folder).as_posix())
    _require(actual == records.keys(), f"Manifest does not cover all files in {folder.name}")
    return members | {manifest}


def payload():
    """Build both complete host inventories before any connection or write."""
    upstream = _upstream()
    _catalog(upstream)
    common = {Path(__file__).resolve(), UPSTREAM, CATALOG, _file(SOURCE / "README.md")}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql"))
    result = {}
    for host in HOSTS:
        paths = set(common)
        for folder in AUDITS[host]:
            paths.update(_audit(folder, upstream))
        result[host] = {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                        for p in sorted(paths)}
    return result


def plan():
    index = dict(version=9, files=payload(),
                 data="Longscan catalog and domain audits on the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing longscan release differs from local evidence")
        _check_receipts(index, prior["receipts"])
    return index


def publish(upload=False):
    exists = TARGET.exists()
    if not exists and not upload:
        raise FileNotFoundError(TARGET)
    index = plan()
    encoded = canon(index)
    if not exists:
        for host in HOSTS:
            print(send(host, encoded, False), flush=True)
    receipts = [send(host, encoded, True) for host in HOSTS]
    _check_receipts(index, receipts)
    _require(payload() == index["files"], "Longscan evidence changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", "--plan", action="store_true", help="local verification only")
    mode.add_argument("--publish", action="store_true", help="publish once or verify the existing release")
    args = parser.parse_args()
    print(json.dumps(plan() if args.dry_run else publish(args.publish), ensure_ascii=False, indent=2))
