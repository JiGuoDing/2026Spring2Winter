"""Deliver the additional evidence and measured cache runs from dataset/history.

Use --plan for a local check, --publish to create a new receipt, and no flags
to verify an existing receipt on both hosts. An existing release is read-only.
"""
import argparse
import json
from pathlib import Path
import re

from chain.distribute import _check_receipts, _read, _require
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

UPSTREAM = RESULTS / "scale_feb_v5/distribution.json"
TARGET = RESULTS / "continuity_distribution.json"
PAGES = RESULTS / "continuity_pages"
REPORTS = RESULTS / "continuity_reports"
FINANCE = RESULTS / "continuity_finance"
CACHE = RESULTS / "cache_feb_v5"


def _file(path):
    """Accept only real files under the history tree, never linked inputs."""
    if not path.is_file():
        raise FileNotFoundError(path)
    _require(path.is_relative_to(HISTORY) and path.resolve() == path, f"Invalid path: {path}")
    return path


def _inventory(folder, source=False):
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    paths = set()
    for path in folder.rglob("*"):
        if "__pycache__" in path.parts or path.is_dir():
            continue
        if source and path.suffix not in (".py", ".sql"):
            continue
        if not source and path.suffix in (".log", ".tmp", ".part", ".stderr", ".stdout"):
            continue
        paths.add(_file(path))
    _require(paths, f"No deliverable files: {folder}")
    return paths


def _declared(folder, records):
    """Verify every declared member locally before making any connection."""
    _require(isinstance(records, dict) and records, f"Empty file list: {folder}")
    paths = set()
    for name, pin in records.items():
        path = folder / name
        _require(path.is_relative_to(folder) and path.relative_to(folder).as_posix() == name
                 and ".." not in path.parts, "Bad relative name: " + name)
        _file(path)
        if isinstance(pin, dict):
            if "bytes" in pin:
                _require(path.stat().st_size == pin["bytes"], "Wrong length: " + name)
            pin = pin["sha256"]
        _require(digest(path) == pin, "Digest mismatch: " + name)
        paths.add(path)
    return paths


def _complete(folder, paths):
    extra = _inventory(folder) - paths
    _require(not extra, "Unlisted files: " + ", ".join(sorted(str(p.relative_to(folder)) for p in extra)))
    return paths


def _upstream():
    signed = _read(_file(UPSTREAM))
    index = signed["index"]
    _require(index["version"] == 5 and set(index["files"]) == set(HOSTS), "Wrong upstream release")
    _check_receipts(index, signed["receipts"])
    files = {name: pin for group in index["files"].values() for name, pin in group.items()}
    for name in ("manifest.json", "requests.jsonl.gz", "bindings.jsonl.gz", "dual/trace.jsonl.gz",
                 "dual/environment.json", "dual/summary.json"):
        key = "results/scale_feb_v5/" + name
        _require(digest(_file(HISTORY / key)) == files[key][1], "Changed upstream input: " + name)
    return {pin[1] for pin in files.values()}


def _pages():
    manifest = _file(PAGES / "manifest.json")
    files = _read(manifest)
    _require({"report.json", "checks.jsonl.gz"} <= files.keys(), "Incomplete page evidence")
    paths = _complete(PAGES, {manifest} | _declared(PAGES, files))
    report = _read(PAGES / "report.json")
    _require(report["inputs"]["results/scale_feb_v5/distribution.json"] == digest(UPSTREAM)
             and report["builder_sha256"] == digest(HISTORY / "continuity/pages.py"), "Page evidence drift")
    _declared(HISTORY / "continuity/sql", {c["detail"] + ".sql": c["detail_sha256"]
                                           for c in report["contracts"].values()})
    return paths


def _finance(previous):
    # Only signed outputs, public SEC filings and their public metadata may be
    # transferred. Never take the entire download directory as a payload.
    summary = _file(FINANCE / "summary.json")
    audit = _read(summary)
    _declared(HISTORY, audit["code"])
    reference = _read(UPSTREAM.parent / "dual/summary.json")
    _require(audit["trace_sha256"] == reference["trace_sha256"]
             and audit["original_stream_requests"] == reference["verified"], "Filing reference drift")
    records = audit["files"]
    standard = {"reports.json", "rows.jsonl.gz", "requests.jsonl.gz"}
    _require(standard <= records.keys() and len(records) == len(standard) + 2 * audit["added_originals"],
             "Incomplete filing evidence")
    fields = {"accession", "accepted", "cik", "compressed_sha256", "form", "index_sha256",
              "period", "ready", "retrieved", "sha256", "size", "source", "url"}
    for name in records.keys() - standard:
        match = re.fullmatch(r"originals/([0-9]{10}-[0-9]{2}-[0-9]{6})\.(html\.gz|json)", name)
        _require(match, "Unrecognized filing artifact: " + name)
        accession = match[1]
        raw, meta = (f"originals/{accession}.{ext}" for ext in ("html.gz", "json"))
        _require(raw in records and meta in records, "Unpaired filing: " + accession)
        if name == meta:
            stamp = _read(_file(FINANCE / meta))
            _require(set(stamp) == fields and stamp["form"] == "10-K" and stamp["accession"] == accession
                     and stamp["compressed_sha256"] == records[raw]
                     and re.fullmatch(r"https://www\.sec\.gov/Archives/edgar/data/\d+/\d+/[A-Za-z0-9_.-]+",
                                      stamp["url"]), "Unexpected filing metadata: " + accession)
    paths = _complete(FINANCE, {summary} | _declared(FINANCE, records))
    return {p for p in paths if p.parent != FINANCE / "originals" or digest(p) not in previous}


def _reports():
    manifest = _file(REPORTS / "manifest.json")
    audit = _read(manifest)
    _require({"audit.json", "contracts.json", "checks.jsonl.gz"} <= audit["files"].keys(),
             "Incomplete report evidence")
    _declared(HISTORY, audit["inputs"])
    return _complete(REPORTS, {manifest} | _declared(REPORTS, audit["files"]))


def _cache():
    from cachebench.dispatch import evidence, folder, name

    summary = _file(CACHE / "summary.json")
    shadow = _file(CACHE / "shadow.json")
    review = _read(summary)
    check = _read(shadow)
    reference = _read(UPSTREAM.parent / "dual/summary.json")
    _require(review["distribution"] == digest(UPSTREAM)
             and review["reference_sha256"] == reference["trace_sha256"]
             and review["verified_outputs"] == 2 * reference["verified"]
             and review["shadow_sha256"] == digest(shadow)
             and review["review"] == digest(HISTORY / "cachebench/review.py")
             and review["build"] == check["build"] == evidence()
             and check["code"] == digest(HISTORY / "cachebench/shadow.py"), "Cache evidence drift")
    blocks = review["blocks"]
    # Do not mix abandoned runs with the active two-arm February build.
    root = folder()
    expected = {host: {root / name(host, f"2025-02-{day:02d}", arm)
                       for day in range(1, 29) for arm in ("final", "joint")} for host in HOSTS}
    paths = set().union(*expected.values())
    _require(set(blocks) == {p.relative_to(CACHE).as_posix() for p in paths},
             "Missing or foreign host/day/arm evidence")
    _require(set(check["checks"]) == {p.name.removesuffix(".json.gz") for p in paths},
             "Offline review does not match the measured build")
    _declared(CACHE, blocks)
    _complete(root, paths)
    return {summary, shadow}, expected


def payload():
    """Build the exact file index locally. No SSH or writes."""
    previous = _upstream()
    common, groups = _cache()
    common.update({UPSTREAM, Path(__file__).resolve()})
    for folder in ("continuity", "cachebench"):
        common.update(_inventory(HISTORY / folder, source=True))
    groups["gpu04"].update(_pages())
    groups["gpu05"].update(_finance(previous) | _reports())
    return {host: {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                   for p in sorted(paths | common)} for host, paths in groups.items()}


def plan():
    index = dict(version=6, files=payload(),
                 data="Additional business evidence and two cache policies on the signed February v5 workload.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(index == prior["index"], "Existing release differs from local evidence")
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
    _require(index["files"] == payload(), "Inputs changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="check the local inputs only")
    mode.add_argument("--publish", action="store_true", help="create a missing release or verify the existing one")
    args = parser.parse_args()
    print(json.dumps(plan() if args.plan else publish(args.publish), ensure_ascii=False, indent=2))
