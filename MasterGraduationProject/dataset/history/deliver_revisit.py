"""Verify and deliver the revisit catalog and Wikimedia evidence from dataset/history.

--dry-run operates locally. --publish can create the first release. Existing
receipts are verified on both hosts without replacing any signed artifacts.
"""
import argparse
import json

import deliver_briefing as previous
from deliver_longscan import _audit, _check_receipts, _file, _inputs, _read, _require, _sources
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "revisit"
UPSTREAM = RESULTS / "briefing_distribution.json"
CATALOG = RESULTS / "revisit_catalog.json"
OBSERVATIONS = RESULTS / "revisit_observations.json"
TARGET = RESULTS / "revisit_distribution.json"
AUDITS = {
    "gpu04": (RESULTS / "revisit_recovery",),
    "gpu05": (RESULTS / "revisit_return",),
}


def _upstream():
    """Bind the inherited paths and prior receipt to both copies of version 11."""
    release = _read(_file(UPSTREAM))
    index = release["index"]
    _require(index["version"] == 11 and set(index["files"]) == set(HOSTS), "Wrong briefing release")
    _check_receipts(index, release["receipts"])
    older = previous._upstream()
    for link in (previous.UPSTREAM, previous.CATALOG):
        name = _file(link).relative_to(HISTORY).as_posix()
        pin = [link.stat().st_size, digest(link)]
        _require(all(index["files"][host].get(name) == pin for host in HOSTS),
                 "Changed briefing input: " + name)
    return (*index["files"].values(), *older)


def _catalog(upstream):
    prior = _read(previous.CATALOG)
    catalog = _read(_file(CATALOG))
    old, paths, goals = prior["paths"], catalog["paths"], catalog["new_goals"]
    _require(prior["count"] == catalog["count"] == 50_101
             and isinstance(old, dict) and len(old) == 28, "Unexpected briefing baseline")
    _require(isinstance(paths, dict) and isinstance(goals, list)
             and all(isinstance(name, str) and name.strip() for name in goals)
             and len(paths) == len(old) + len(goals)
             and paths.keys() - old.keys() == set(goals)
             and all(name in paths and paths[name] == value for name, value in old.items()),
             "Inherited paths or new revisit goals disagree with the catalog")
    _inputs(catalog["inputs"], upstream)
    _require(OBSERVATIONS.relative_to(HISTORY).as_posix() in catalog["inputs"],
             "Catalog does not bind revisit observations")
    _read(OBSERVATIONS)


def payload():
    """Verify both Wikimedia manifests before selecting the files for each host."""
    upstream = _upstream()
    _catalog(upstream)
    common = {UPSTREAM, CATALOG, OBSERVATIONS, _file(SOURCE / "README.md"),
              _file(SOURCE / "observations.py"),
              _file(HISTORY / "deliver_revisit.py"), _file(HISTORY / "test_deliver_revisit.py")}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql"))
    groups = {}
    for host in HOSTS:
        files = set(common)
        for folder in AUDITS[host]:
            files.update(_audit(folder, upstream))
        groups[host] = {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                        for p in sorted(files)}
    return groups


def plan():
    index = dict(version=12, files=payload(),
                 data="Revisit paths and Wikimedia audits on the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing revisit release differs from local evidence")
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
    _require(index["files"] == payload(), "Revisit evidence changed during transfer")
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
