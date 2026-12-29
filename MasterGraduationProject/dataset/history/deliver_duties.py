"""Verify and deliver the duties catalog and audit evidence from dataset/history.

--dry-run operates locally. --publish can create the first release. Existing
receipts are verified on both hosts without replacing any signed artifacts.
"""
import argparse
import json

import deliver_followup as previous
from deliver_longscan import _audit, _check_receipts, _file, _inputs, _read, _require, _sources
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "duties"
UPSTREAM = RESULTS / "followup_distribution.json"
CATALOG = RESULTS / "duties_catalog.json"
TARGET = RESULTS / "duties_distribution.json"
WIKI = RESULTS / "duties_wiki"
OBSERVATIONS = RESULTS / "duties_observations.json"


def _upstream():
    """Bind the inherited paths and prior receipt to both copies of version 13."""
    release = _read(_file(UPSTREAM))
    index = release["index"]
    _require(index["version"] == 13 and set(index["files"]) == set(HOSTS), "Wrong followup release")
    _check_receipts(index, release["receipts"])
    older = previous._upstream()
    for link in (previous.UPSTREAM, previous.CATALOG):
        name = _file(link).relative_to(HISTORY).as_posix()
        pin = [link.stat().st_size, digest(link)]
        _require(all(index["files"][host].get(name) == pin for host in HOSTS),
                 "Changed followup input: " + name)
    return (*index["files"].values(), *older)


def _catalog(upstream):
    prior = _read(previous.CATALOG)
    catalog = _read(_file(CATALOG))
    old, paths, goals = prior["paths"], catalog["paths"], catalog["new_goals"]
    _require(prior["count"] == catalog["count"] == 50_101
             and isinstance(old, dict) and len(old) == 34, "Unexpected followup baseline")
    _require(isinstance(paths, dict) and isinstance(goals, list) and len(goals) == 1
             and all(isinstance(name, str) and name.strip() for name in goals)
             and len(paths) == len(old) + len(goals)
             and paths.keys() - old.keys() == set(goals)
             and all(name in paths and paths[name] == value for name, value in old.items()),
             "Inherited paths or new duties goals disagree with the catalog")
    _inputs(catalog["inputs"], upstream)
    for path in (OBSERVATIONS, WIKI / "manifest.json"):
        _require(path.relative_to(HISTORY).as_posix() in catalog["inputs"],
                 "Missing catalog input: " + path.name)


def _observations(upstream):
    metrics = _read(_file(OBSERVATIONS))
    _require(metrics["requests"] == 50_101, "Wrong observation count")
    _inputs(metrics["code_sha256"], upstream)
    _inputs(metrics["inputs_sha256"], upstream)
    return {OBSERVATIONS}


def payload():
    """Keep observation statistics on gpu04 and the Wikimedia audit on gpu05."""
    upstream = _upstream()
    _catalog(upstream)
    common = {UPSTREAM, CATALOG, _file(SOURCE / "README.md"),
              _file(HISTORY / "deliver_duties.py"), _file(HISTORY / "test_deliver_duties.py")}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql") or p.name == "README.md")
    _require(sum(p.suffix == ".sql" for p in common) == 1, "Expected one new duties SQL file")
    evidence = {"gpu04": _observations(upstream), "gpu05": _audit(WIKI, upstream)}
    return {host: {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                   for p in sorted(common | evidence[host])}
            for host in HOSTS}


def plan():
    index = dict(version=14, files=payload(),
                 data="One new query and the corresponding Wikimedia audit on the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing duties release differs from local evidence")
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
    _require(index["files"] == payload(), "Duties evidence changed during transfer")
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
