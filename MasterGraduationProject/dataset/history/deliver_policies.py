"""Sign both SQL versions of the policy evaluation from dataset/history.

--plan checks local files without writing or connecting. --publish may add a
new release. An existing receipt is always checked read-only on both hosts.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from chain.distribute import _check_receipts, _read, _require
from deliver_continuity import _complete, _declared, _file, _inventory
from unified.distribute import HOSTS, send
from unified.generate import HISTORY, RESULTS, canon, digest, save

TARGET = RESULTS / "policy_distribution.json"
OUT = RESULTS / "policy_feb_v5"
JOIN = RESULTS / "policy_revised_v5"
PAGES = RESULTS / "affinity_pages"
REPORTS = RESULTS / "affinity_reports"
DIAGNOSIS = RESULTS / "policy_diagnosis"
POLICIES = HISTORY / "policies"
AFFINITY = HISTORY / "affinity"
DAYS = tuple(f"2025-02-{n:02d}" for n in range(1, 29))
ROUNDS = ("r0", "r1")
METHODS = ("lru", "gdsf", "avoided")
ARMS = ("final", "joint")


def _upstream():
    """Follow the local two-host receipts without copying prior data again."""
    links = (RESULTS / "scale_feb_v5/distribution.json", RESULTS / "continuity_distribution.json",
             RESULTS / "cache_order_feb_v5/distribution.json")
    previous = None
    for path in links:
        signed = _read(_file(path))
        index = signed["index"]
        _require(set(index["files"]) == set(HOSTS), f"Wrong hosts: {path}")
        _check_receipts(index, signed["receipts"])
        if previous:
            name = previous.relative_to(HISTORY).as_posix()
            pin = [previous.stat().st_size, digest(previous)]
            _require(all(index["files"][h].get(name) == pin for h in HOSTS), "Unlinked release: " + name)
        previous = path
    return set(links)


def _sources(folder):
    files = {p for p in _inventory(folder) if p.suffix in (".py", ".sql", ".md")}
    _require(any(p.suffix == ".py" for p in files), f"Missing source files: {folder}")
    return files


def _evidence(folder, records, required):
    _require(required <= records.keys(), f"Incomplete evidence in {folder}: {sorted(required - records.keys())}")
    members = _declared(folder, records)
    return _complete(folder, members | {_file(folder / "manifest.json")})


def _pages():
    records = _read(_file(PAGES / "manifest.json"))
    paths = _evidence(PAGES, records, {"report.json", "checks.jsonl.gz"})
    report = _read(PAGES / "report.json")
    _declared(HISTORY, {"affinity/pages.py": report["builder_sha256"],
                        "continuity/pages.py": report["support_sha256"]})
    _declared(AFFINITY / "sql", {c["detail"] + ".sql": c["detail_sha256"]
                                 for c in report["contracts"].values()})
    return paths


def _reports():
    manifest = _read(_file(REPORTS / "manifest.json"))
    _declared(HISTORY, manifest["inputs"])
    return _evidence(REPORTS, manifest["files"], {"audit.json", "contracts.json", "checks.jsonl.gz"})


def _diagnosis():
    manifest = _read(_file(DIAGNOSIS / "manifest.json"))
    _declared(HISTORY, manifest["inputs"])
    _declared(POLICIES, manifest["code"])
    return _evidence(DIAGNOSIS, manifest["outputs"], {
        "summary.json", "by_tool.json", "by_day.json", "changed.jsonl.gz", "edit_neighbors.json",
    })


def _split(blocks, base=OUT):
    """Require every combination exactly once in a single content-addressed build."""
    _require(isinstance(blocks, dict) and blocks, "Missing measured blocks")
    key = next(iter(blocks)).partition("/")[0]
    _require(re.fullmatch("[0-9a-f]{20}", key), "Invalid build directory")
    groups = {}
    for host in HOSTS:
        groups[host] = {base / key / f"{host}_{day}_{rnd}_{method}_{arm}.json.gz"
                        for day in DAYS for rnd in ROUNDS for method in METHODS for arm in ARMS}
    expected = {p.relative_to(base).as_posix() for paths in groups.values() for p in paths}
    if blocks.keys() != expected:
        missing = sorted(expected - blocks.keys())
        extra = sorted(blocks.keys() - expected)
        raise ValueError(f"Policy blocks differ: {len(missing)} missing {missing[:2]}, "
                         f"{len(extra)} unexpected {extra[:2]}")
    return groups


def _calibration(base=OUT):
    path = _file(base / "calibration.json")
    calibration = _read(path)
    source = "efficient.py" if base == JOIN else "calibrate.py"
    _require(calibration["source"] == digest(RESULTS / "cache_feb_v5/summary.json")
             and calibration["code"] == digest(POLICIES / source)
             and set(calibration["daily"]) == {f"{host}_{day}" for host in HOSTS for day in DAYS},
             f"Changed or incomplete calibration: {base.name}")
    if base == JOIN:
        _require(calibration["join_sha256"] == digest(OUT / "join_check.json"),
                 "Revised calibration refers to a different join comparison")
    return path


def _supplements(report):
    from policies.plan_check import evidence, program

    opportunity = _file(OUT / "opportunity.json")
    factors = _file(OUT / "factors.json")
    join_check = _file(OUT / "join_check.json")
    for path in (opportunity, factors):
        _require(report[path.stem + "_sha256"] == digest(path), "Policy evidence drift: " + path.name)
    comparison = _read(join_check)
    stamp = comparison["build"]
    cases = comparison["cases"]
    _require(stamp["code"] == digest(POLICIES / "plan_check.py")
             and stamp["inputs"] == evidence() and stamp["program"] == sha256(program()).hexdigest()
             and comparison["hello"]["ready"] == "gpu04"
             and len({row["id"] for row in cases}) == len(cases) == 319,
             "Changed or incomplete join comparison")
    analysis = _read(factors)
    _require(analysis["code"] == digest(POLICIES / "factors.py")
             and analysis["shadow"] == digest(OUT / "shadow.json")
             and analysis["calibration"] == digest(OUT / "calibration.json"), "Factor analysis drift")
    audit = _read(opportunity)
    _require(audit["code"] == digest(POLICIES / "opportunity.py"), "Opportunity review changed")
    _declared(HISTORY, audit["inputs"])
    return {join_check, opportunity, factors}


def _series(base, runner):
    """Each SQL version must independently cover the full matrix in its own build."""
    summary = _file(base / "summary.json")
    report = _read(summary)
    calibration = _calibration(base)
    shadow = _file(base / "shadow.json")
    check = _read(shadow)
    slots = {f"{h}_{day}_{m}_{arm}" for h in HOSTS for day in DAYS for m in METHODS for arm in ARMS}
    _require(check["code"] == digest(POLICIES / "shadow.py")
             and check["build"] == report["build"] == runner.evidence()
             and set(check["checks"]) == slots, f"Decision review drift: {base.name}")
    reference = _read(RESULTS / "scale_feb_v5/dual/summary.json")
    _require(report["review"] == digest(POLICIES / "review.py")
             and report["reference"] == reference["trace_sha256"]
             and report["verified_outputs"] == len(ROUNDS) * len(METHODS) * len(ARMS) * reference["verified"]
             and report["calibration"] == digest(calibration)
             and report["shadow_sha256"] == digest(shadow), f"Policy evidence drift: {base.name}")
    if base == JOIN:
        _require(report["join_sha256"] == digest(OUT / "join_check.json")
                 and report["adapter"] == digest(POLICIES / "join_shadow.py"), "Join review changed")
    groups = _split(report["blocks"], base)
    from policies.collect import folder as complete_folder
    root = complete_folder(runner)
    resume = _file(base/"recovery.json")
    rec = _read(resume)
    _require(rec["source"] == runner.folder().name and rec["complete"] == root.name
             and rec["wrapper"] == digest(POLICIES/"resume.py")
             and rec["code"] == digest(POLICIES/"collect.py")
             and report["recovery_sha256"] == digest(resume), "Recovery drift")
    _require(all(p.parent == root for paths in groups.values() for p in paths),
             f"Wrong block directory: {base.name}")
    blocks = _declared(base, report["blocks"])
    _complete(root, blocks)
    common = {summary, calibration, shadow, resume}
    if base == OUT:
        common.update(_supplements(report))
    return common, groups


def payload():
    """Construct the deterministic host inventories before any SSH call."""
    from policies import dispatch, efficient

    common, groups = _series(OUT, dispatch)
    revised, blocks = _series(JOIN, efficient)
    common.update(revised)
    for host in HOSTS:
        groups[host].update(blocks[host])
    common.add(Path(__file__).resolve())
    common.update(_upstream())
    common.update(_sources(POLICIES))
    common.update(_sources(AFFINITY))
    groups["gpu04"].update(_pages() | _diagnosis())
    groups["gpu05"].update(_reports())
    return {host: {p.relative_to(HISTORY).as_posix(): [p.stat().st_size, digest(p)]
                   for p in sorted(paths | common)} for host, paths in groups.items()}


def plan():
    index = dict(version=7, files=payload(),
                 data="February v5 policy comparisons, prior-day calibration and separate business checks.")
    if TARGET.exists():
        prior = _read(_file(TARGET))
        _require(prior["index"] == index, "Local evidence differs from the existing policy release")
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
    _require(index["files"] == payload(), "Policy evidence changed during transfer")
    if not exists:
        save(TARGET, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", "--dry-run", action="store_true", help="local verification only")
    mode.add_argument("--publish", action="store_true", help="add a missing release or verify existing receipts")
    args = parser.parse_args()
    print(json.dumps(plan() if args.plan else publish(args.publish), ensure_ascii=False, indent=2))
