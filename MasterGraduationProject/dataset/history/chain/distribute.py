"""Publish an immutable two-host release. Without --publish, only verify receipts.

Run from dataset/history. The previous development release is linked by its
complete signed index. Each new worker's actual inputs are retained on its host.
"""
import argparse
from hashlib import sha256
import json

from chain.generate import HERE, HISTORY, OUT, canon, digest, save
from unified.distribute import BASE, HOSTS, send


def _read(path):
    return json.loads(path.read_bytes())


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _check_receipts(index, receipts):
    release = sha256(canon(index).encode()).hexdigest()
    expected = []
    for host in HOSTS:
        files = index["files"][host]
        expected.append(dict(host=host, path=BASE + "/" + release, index_sha256=release,
                             files=len(files), bytes=sum(size for size, _ in files.values())))
    _require(receipts == expected, "Incomplete or inconsistent host receipts")


def _checked(base, records):
    for name, expected in records.items():
        path = base / name
        _require(path.is_relative_to(base) and path.resolve() == path and path.is_file(),
                 "Invalid indexed file: " + name)
        _require(digest(path) == expected, "Digest mismatch: " + name)
        yield path


def _universe():
    folder = HISTORY / "results/chain_sources"
    manifest = _read(folder / "universe_manifest.json")
    source = manifest["source"]["spec"]
    pins = {v["file"]: v["sha256"] for v in manifest["tables"].values()}
    pins["universe_stream.json.gz"] = manifest["source_stream_sha256"]
    paths = set(_checked(folder, pins))
    paths.update(p for p in folder.glob("universe*") if p.is_file())
    paths.update(_checked(HISTORY, {
        "chain/universe_extract.py": source["source_code"],
        "chain/universe_build.py": manifest["builder_sha256"],
        "live/objects_build.py": manifest["validation_sha256"],
        "results/live_sources/objects_manifest.json": source["live_hash"],
    }))
    # Small source receipts link the second extension to the original frame.
    # The physical full-site partitions stay on their storage hosts.
    n = manifest["candidate_checkpoint"]
    review = HISTORY / f"results/review_status{n}.json"
    frame = HISTORY / f"results/childguard{n}.json"
    _require(_read(review)["combined_sha256"] == _read(frame)["report"]["combined_sha256"] == source["frame"],
             "Candidate frame differs from the scope builder")
    paths.update([review, frame, HISTORY / "results/febdays540.json"])
    return paths


def payload():
    """Construct and verify the release plan locally without creating any files."""
    manifest = _read(OUT / "manifest.json")
    trace = _read(OUT / "dual/summary.json")
    env = _read(OUT / "dual/environment.json")
    quality = _read(OUT / "quality.json")
    previous = HISTORY / "results/live_feb_v3/distribution.json"
    link = _read(previous)
    _require(link["index"]["version"] == 3, "Wrong previous development release")
    _check_receipts(link["index"], link["receipts"])
    _require(set(env) == set(HOSTS), "Missing worker metadata")
    _require(trace["distributed"] and trace["no_application_cache"]
             and trace["verified"] == manifest["count"] > 0, "Incomplete uncached replay")
    _require(trace["manifest_sha256"] == digest(OUT / "manifest.json")
             and trace["environment_sha256"] == digest(OUT / "dual/environment.json")
             and trace["trace_sha256"] == digest(OUT / "dual/trace.jsonl.gz"), "Replay drift")
    if "trace_sha256" in quality:
        _require(quality["trace_sha256"] == trace["trace_sha256"], "Quality review of another trace")
    if "precedents_sha256" in quality:
        _require(quality["precedents_sha256"] == digest(OUT / "precedents.jsonl.gz"), "Precedent drift")

    common = {previous, HERE / "README.md", *(OUT / n for n in ("manifest.json", "policy.json", "dual/environment.json",
                                            "dual/summary.json", "quality.json"))}
    groups = {h: set(common) for h in HOSTS}
    groups["gpu04"].update(OUT / n for n in ("users.json", "objects.json", "requests.jsonl.gz"))
    groups["gpu05"].update(OUT / n for n in ("bindings.jsonl.gz", "precedents.jsonl.gz", "dual/trace.jsonl.gz"))
    for host in HOSTS:
        worker = env[host]
        _require(worker["host"] == host and worker["files"], "Wrong worker: " + host)
        groups[host].update(_checked(HISTORY, worker["files"]))

    # Include every input even when a generator-only dependency was not sent
    # to a worker. Keep large source captures separate from the query tables.
    remaining = set(_checked(OUT, manifest["files"]))
    remaining.update(_checked(HISTORY, manifest["input_sha256"]))
    remaining.update(_checked(HISTORY, trace["code"]))
    remaining.update(HERE.glob("*.py"))
    remaining.update((HERE / "sql").glob("*.sql"))
    remaining.add(HISTORY / "unified/distribute.py")
    remaining.update(_universe())
    groups["gpu05"].update(remaining - groups["gpu04"])
    result = {}
    for host, paths in groups.items():
        result[host] = {}
        for path in sorted(paths):
            _require(path.resolve() == path and path.is_file(), "Invalid release path: " + str(path))
            result[host][path.relative_to(HISTORY).as_posix()] = [path.stat().st_size, digest(path)]
    return result


def publish(upload=False):
    target = OUT / "distribution.json"
    if upload:
        from chain import quality
        quality.verify()
    index = dict(version=4, files=payload(),
                 data="Development workload. Generated questions and times, historical sources, no application cache.")
    prior = _read(target) if target.exists() else None
    if prior is not None:
        _require(index == prior["index"], "Local build differs from signed release")
        _check_receipts(index, prior["receipts"])
    elif not upload:
        raise FileNotFoundError(target)
    encoded = canon(index)
    if upload:
        for host in HOSTS:
            print(send(host, encoded, False), flush=True)
    receipts = [send(host, encoded, True) for host in HOSTS]
    _check_receipts(index, receipts)
    _require(index["files"] == payload(), "Files changed during transfer")
    if prior is None:
        save(target, dict(index=index, receipts=receipts))
    return receipts


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--publish", action="store_true")
    print(json.dumps(publish(parser.parse_args().publish), indent=2))
