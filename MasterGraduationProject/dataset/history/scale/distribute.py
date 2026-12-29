"""Verify the February scale release. Only --publish can add files on either host.

Run from dataset/history after the replay and cross-task review. The shared
release store is content-addressed. Worker directories are separate from it.
"""
import argparse
from hashlib import sha256
import json

from chain.distribute import _check_receipts, _checked, _require
from scale.generate import HERE, HISTORY, OUT, SOURCE, ancestor, canon, data, digest, save
from scale.remote import ROOT, WHEEL_SHA, _payload
from scale.universe_extract import inputs
from unified.distribute import HOSTS, send


def _previous(manifest, trace):
    previous = ancestor.OUT / "distribution.json"
    link = data(previous)
    index = link["index"]
    _require(index["version"] == 4 and set(index["files"]) == set(HOSTS), "Unexpected prior release")
    _check_receipts(index, link["receipts"])
    # Bind both the inherited input and the replay comparison to the old receipts.
    name = "results/chain_feb_v4/manifest.json"
    old_trace = "results/chain_feb_v4/dual/trace.jsonl.gz"
    _require(manifest["input_sha256"][name] == index["files"]["gpu04"][name][1]
             and trace["old_trace_sha256"] == index["files"]["gpu05"][old_trace][1]
             and trace["old_results_reproduced"] == manifest["old"]
             == data(HISTORY / name)["count"] == 11_626, "Wrong inherited inputs or results")
    return previous


def _check_levels(manifest):
    levels = data(OUT / "levels.json")
    target = data(OUT / "policy.json")["settings"]["target"]
    counts = [level["count"] for level in levels]
    _require(len(counts) >= 2 and [level["wave"] for level in levels] == list(range(len(counts)))
             and all(a < b for a, b in zip(counts, counts[1:]))
             and counts[0] == manifest["old"] and counts[-1] == manifest["count"]
             and counts[-1] - counts[0] == manifest["new"]
             and counts[-2] < target == 50_000 <= counts[-1], "Invalid cumulative user waves")


def _universe():
    manifest = SOURCE / "universe_manifest.json"
    meta = data(manifest)
    spec = inputs()
    _require(meta["source"]["spec"] == spec and meta["candidate_checkpoint"] == spec["candidate_checkpoint"],
             "Source projection differs from its frozen input")
    pins = {part["file"]: part["sha256"] for part in meta["tables"].values()}
    pins["universe_stream.json.gz"] = meta["source_stream_sha256"]
    paths = set(_checked(SOURCE, pins))
    paths.update(_checked(HISTORY, {
        "scale/universe_build.py": meta["builder_sha256"],
        "scale/universe_extract.py": spec["source_code"],
        "live/objects_build.py": meta["validation_sha256"],
        "results/live_sources/objects_manifest.json": spec["live_hash"],
        "results/chain_sources/universe_manifest.json": spec["chain_hash"],
    }))
    n = spec["candidate_checkpoint"]
    paths.update({manifest, HISTORY / f"results/review_status{n}.json",
                  HISTORY / f"results/childguard{n}.json", HISTORY / "results/febdays540.json"})
    return paths


def _worker_files(host, receipt):
    expected = {name: sha256(blob).hexdigest() for name, blob in _payload(host).items()}
    key = sha256(json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(receipt["host"] == host and receipt["files"] == expected
             and receipt["manifest_sha256"] == key
             and receipt["directory"] == ROOT + "/scale_20261228/" + key
             and receipt["wheel_sha256"] == WHEEL_SHA and receipt["threads"] == 1,
             "Worker inputs or deployment changed on " + host)
    return _checked(HISTORY, expected)


def _sources():
    # Include the new independent checkers and tests, plus imports used only
    # by the coordinator. Old request and answer bytes remain in prior releases.
    paths = set(HERE.glob("*.py"))
    paths.update((HERE / "sql").glob("*.sql"))
    for package in ("unified", "expanded", "live", "chain"):
        folder = HISTORY / package
        paths.update(folder / name for name in ("generate.py", "quality.py", "replay.py", "remote.py"))
        paths.update(folder.glob("language*.py"))
    paths.update(HISTORY / name for name in (
        "unified/distribute.py", "expanded/sec_portfolios.json", "expanded/wiki_audit.py",
        "live/objects_extract.py", "chain/check.py", "chain/test_check.py",
        "chain/execute.py", "chain/distribute.py",
    ))
    return paths


def payload():
    """Check all local evidence and construct a two-host plan without SSH or writes."""
    manifest = data(OUT / "manifest.json")
    trace = data(OUT / "dual/summary.json")
    env = data(OUT / "dual/environment.json")
    quality = data(OUT / "quality.json")
    previous = _previous(manifest, trace)
    _require({"levels.json", "requests.jsonl.gz", "bindings.jsonl.gz", "users.json",
              "objects.json", "policy.json"} <= manifest["files"].keys(), "Incomplete inputs")
    _check_levels(manifest)
    calls = trace["calls_by_host"]
    _require(set(env) == set(calls) == set(HOSTS) and min(calls.values()) > 0
             and sum(calls.values()) == trace["sql_calls"] and trace["distributed"]
             and trace["no_application_cache"] and trace["verified"] == manifest["count"],
             "Incomplete two-host replay")
    _require(trace["manifest_sha256"] == digest(OUT / "manifest.json")
             and trace["environment_sha256"] == digest(OUT / "dual/environment.json")
             and trace["trace_sha256"] == digest(OUT / "dual/trace.jsonl.gz"), "Replay drift")
    _require(quality["trace_sha256"] == trace["trace_sha256"]
             and quality["precedents_sha256"] == digest(OUT / "precedents.jsonl.gz"),
             "Cross-task review drift")

    common = {previous, *(OUT / name for name in ("manifest.json", "policy.json", "levels.json",
              "dual/environment.json", "dual/summary.json", "quality.json"))}
    groups = {host: common.union(_worker_files(host, env[host])) for host in HOSTS}
    groups["gpu04"].update(OUT / name for name in ("users.json", "objects.json", "requests.jsonl.gz"))
    groups["gpu05"].update(OUT / name for name in ("bindings.jsonl.gz", "precedents.jsonl.gz", "dual/trace.jsonl.gz"))
    remaining = _sources() | _universe()
    for root, records in ((OUT, manifest["files"]), (HISTORY, manifest["input_sha256"]), (HISTORY, trace["code"])):
        remaining.update(_checked(root, records))
    if "code" in quality:
        code = quality["code"]
        remaining.update(_checked(HISTORY, {"scale/quality.py": code} if isinstance(code, str) else code))
    groups["gpu05"].update(remaining - groups["gpu04"])

    result = {}
    for host, paths in groups.items():
        result[host] = {}
        for path in sorted(paths):
            name = path.relative_to(HISTORY)
            _require(path.resolve() == path and path.is_file() and name.parts[0] != "private",
                     "Invalid release file: " + str(path))
            result[host][name.as_posix()] = [path.stat().st_size, digest(path)]
    return result


def publish(upload=False):
    target = OUT / "distribution.json"
    prior = data(target) if target.exists() else None
    if prior is None and not upload:
        raise FileNotFoundError(target)
    index = dict(version=5, files=payload(),
                 data="Development workload. Generated questions and arrivals on historical data. No application cache.")
    if prior is not None:
        _require(index == prior["index"], "Local build differs from existing release")
        _check_receipts(index, prior["receipts"])
    encoded = canon(index)
    if upload:
        for host in HOSTS:
            print(send(host, encoded, False), flush=True)
    receipts = [send(host, encoded, True) for host in HOSTS]
    _check_receipts(index, receipts)
    _require(payload() == index["files"], "Files changed during transfer")
    if prior is None:
        save(target, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true")
    print(json.dumps(publish(parser.parse_args().publish), indent=2))
