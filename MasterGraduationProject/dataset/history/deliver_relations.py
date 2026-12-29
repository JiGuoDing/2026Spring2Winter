"""Check and deliver the relation catalog and its two domain audits.

Run from dataset/history. --dry-run is local only. --publish creates the
first receipt. Without flags, an existing receipt is verified on both hosts.
"""
import argparse
import json
from pathlib import Path

from chain.distribute import _check_receipts, _read, _require
from deliver_continuity import _declared, _file
from deliver_policies import _evidence, _sources, _upstream as policy_links
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

SOURCE = HISTORY / "relations"
UPSTREAM = RESULTS / "policy_distribution.json"
CATALOG = RESULTS / "relations_catalog.json"
TARGET = RESULTS / "relations_distribution.json"
AUDITS = {"gpu04": RESULTS / "relations_pages", "gpu05": RESULTS / "relations_reports"}
AUDIT_FILES = {"audit.json", "contracts.json", "checks.jsonl.gz"}
PAGE_FILES = {"report.json", "checks.jsonl.gz"}


def _upstream():
    """Validate the policy receipts and their earlier links without redistributing them."""
    release = _read(_file(UPSTREAM))
    index = release["index"]
    _require(index["version"] == 7 and set(index["files"]) == set(HOSTS), "Wrong policy release")
    _check_receipts(index, release["receipts"])
    for link in policy_links():
        name = link.relative_to(HISTORY).as_posix()
        expected = [link.stat().st_size, digest(link)]
        _require(all(index["files"][h].get(name) == expected for h in HOSTS),
                 "Changed upstream receipt: " + name)
    return index["files"]


def _catalog(upstream):
    catalog = _read(_file(CATALOG))
    paths = catalog["paths"]
    _require(catalog["count"] == 50_101 and isinstance(paths, dict) and len(paths) == 13,
             "Expected 50,101 requests and 13 relation paths")
    for child, spec in paths.items():
        _require(child and (not isinstance(spec, dict) or spec.get("child", child) == child),
                 "Child key mismatch: " + child)
    # Inputs are verification references only. Some point to earlier releases.
    inputs = catalog["inputs"]
    _declared(HISTORY, inputs)
    for name, sha in inputs.items():
        for files in upstream.values():
            if name in files:
                _require(files[name][1] == sha, "Catalog disagrees with the policy release: " + name)


def _audit(folder):
    manifest = _read(_file(folder / "manifest.json"))
    if folder == AUDITS["gpu04"] and manifest.keys() == PAGE_FILES:
        return _evidence(folder, manifest, PAGE_FILES)
    _declared(HISTORY, manifest["inputs"])
    records = manifest["files"]
    _require(records.keys() == AUDIT_FILES, f"Unexpected audit contents: {folder.name}")
    return _evidence(folder, records, AUDIT_FILES)


def payload():
    """Only common source files, the catalog, the policy receipt and the two named audits."""
    _catalog(_upstream())
    common = {_file(SOURCE / "README.md"), Path(__file__).resolve(), UPSTREAM, CATALOG}
    common.update(p for p in _sources(SOURCE) if p.suffix in (".py", ".sql"))
    return {host: {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                   for p in sorted(common | _audit(AUDITS[host]))} for host in HOSTS}


def plan():
    index = dict(version=8, files=payload(),
                 data="Thirteen relation paths and two separate audits of the unchanged February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing relation release differs from local evidence")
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
    _require(payload() == index["files"], "Relation evidence changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", "--plan", action="store_true", help="verify the local inventory only")
    mode.add_argument("--publish", action="store_true", help="publish once or check the existing receipt")
    args = parser.parse_args()
    print(json.dumps(plan() if args.dry_run else publish(args.publish), ensure_ascii=False, indent=2))
