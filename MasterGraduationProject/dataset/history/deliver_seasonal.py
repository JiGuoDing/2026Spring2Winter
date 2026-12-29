"""Deliver the seasonal catalog and its website and revision evidence.

Run from dataset/history. --dry-run checks the local inventory only. --publish
can add an unsigned build. Existing releases are always verified read-only.
"""
import argparse
import json

import deliver_longscan as previous
from deliver_longscan import _audit, _check_receipts, _file, _inputs, _read, _require, _sources
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "seasonal"
UPSTREAM = RESULTS / "longscan_distribution.json"
CATALOG = RESULTS / "seasonal_catalog.json"
TARGET = RESULTS / "seasonal_distribution.json"
AUDITS = {
    "gpu04": (RESULTS / "seasonal_web", RESULTS / "seasonal_weekdays"),
    "gpu05": (RESULTS / "seasonal_edits",),
}


def _upstream():
    """Bind v10 to the v9 receipts and verify the earlier link on both hosts."""
    parent = _read(_file(UPSTREAM))
    index = parent["index"]
    _require(index["version"] == 9 and set(index["files"]) == set(HOSTS), "Wrong longscan release")
    _check_receipts(index, parent["receipts"])
    older = previous._upstream()
    link = previous.UPSTREAM
    name = link.relative_to(HISTORY).as_posix()
    pin = [link.stat().st_size, digest(link)]
    _require(all(index["files"][h].get(name) == pin for h in HOSTS), "Changed relations receipt")
    return (*index["files"].values(), *older)


def _catalog(upstream):
    catalog = _read(_file(CATALOG))
    paths = catalog["paths"]
    _require(catalog["count"] == 50_101 and isinstance(paths, dict) and len(paths) == 24
             and all(name.strip() for name in paths), "Expected 50,101 requests and 24 named paths")
    _inputs(catalog["inputs"], upstream)


def payload():
    """Verify all references, then select the shared files and each host's audits."""
    upstream = _upstream()
    _catalog(upstream)
    common = {UPSTREAM, CATALOG, _file(SOURCE / "README.md"),
              _file(HISTORY / "deliver_seasonal.py"), _file(HISTORY / "test_deliver_seasonal.py")}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql"))
    result = {}
    for host in HOSTS:
        # The longscan validator checks every input and member, including
        # nested paths. Referenced private inputs stay outside the payload.
        files = set(common)
        for folder in AUDITS[host]:
            files.update(_audit(folder, upstream))
        result[host] = {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                        for p in sorted(files)}
    return result


def plan():
    index = dict(version=10, files=payload(),
                 data="Seasonal catalog and three audits of the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing seasonal release differs from local evidence")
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
    _require(index["files"] == payload(), "Seasonal evidence changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", "--plan", action="store_true", help="local verification only")
    mode.add_argument("--publish", action="store_true", help="publish once or verify the existing receipt")
    args = parser.parse_args(argv)
    print(json.dumps(plan() if args.dry_run else publish(args.publish), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
