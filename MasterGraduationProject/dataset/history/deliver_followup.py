"""Verify and deliver the follow-up catalog and audit evidence from dataset/history.

--dry-run operates locally. --publish can create the first release. Existing
receipts are verified on both hosts without replacing any signed artifacts.
"""
import argparse
import json

import deliver_revisit as previous
from deliver_longscan import _audit, _check_receipts, _file, _inputs, _read, _require, _sources
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "followup"
UPSTREAM = RESULTS / "revisit_distribution.json"
CATALOG = RESULTS / "followup_catalog.json"
TARGET = RESULTS / "followup_distribution.json"
AUDITS = {
    "gpu04": (RESULTS / "followup_decline",),
    "gpu05": (RESULTS / "followup_peak",),
}


def _upstream():
    """Bind the inherited paths and prior receipt to both copies of version 12."""
    release = _read(_file(UPSTREAM))
    index = release["index"]
    _require(index["version"] == 12 and set(index["files"]) == set(HOSTS), "Wrong revisit release")
    _check_receipts(index, release["receipts"])
    older = previous._upstream()
    for link in (previous.UPSTREAM, previous.CATALOG):
        name = _file(link).relative_to(HISTORY).as_posix()
        pin = [link.stat().st_size, digest(link)]
        _require(all(index["files"][host].get(name) == pin for host in HOSTS),
                 "Changed revisit input: " + name)
    return (*index["files"].values(), *older)


def _catalog(upstream):
    prior = _read(previous.CATALOG)
    catalog = _read(_file(CATALOG))
    old, paths, goals = prior["paths"], catalog["paths"], catalog["new_goals"]
    _require(prior["count"] == catalog["count"] == 50_101
             and isinstance(old, dict) and len(old) == 31, "Unexpected revisit baseline")
    _require(isinstance(paths, dict) and isinstance(goals, list)
             and all(isinstance(name, str) and name.strip() for name in goals)
             and len(paths) == len(old) + len(goals)
             and paths.keys() - old.keys() == set(goals)
             and all(name in paths and paths[name] == value for name, value in old.items()),
             "Inherited paths or new follow-up goals disagree with the catalog")
    _inputs(catalog["inputs"], upstream)


def payload():
    """Verify both follow-up manifests before selecting the files for each host."""
    upstream = _upstream()
    _catalog(upstream)
    common = {UPSTREAM, CATALOG, _file(SOURCE / "README.md"),
              _file(HISTORY / "deliver_followup.py"), _file(HISTORY / "test_deliver_followup.py")}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql") or p.name == "README.md")
    groups = {}
    for host in HOSTS:
        files = set(common)
        for folder in AUDITS[host]:
            files.update(_audit(folder, upstream))
        groups[host] = {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                        for p in sorted(files)}
    return groups


def plan():
    index = dict(version=13, files=payload(),
                 data="Follow-up paths and audit evidence on the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing follow-up release differs from local evidence")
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
    _require(index["files"] == payload(), "Follow-up evidence changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", "--plan", action="store_true", help="check the local inventory only")
    mode.add_argument("--publish", action="store_true", help="publish once or verify the existing receipt")
    args = parser.parse_args(argv)
    print(json.dumps(plan() if args.dry_run else publish(args.publish), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
