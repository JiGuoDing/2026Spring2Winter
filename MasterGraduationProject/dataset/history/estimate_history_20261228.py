"""Read signed 24-archive batches. Only --save writes one new local JSON file."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from math import ceil
from pathlib import Path
import re
import shutil
from statistics import mean, median
import csv

D = Path(__file__).resolve().parent
P, R = D / "private", D / "results"
ZONE = timezone(timedelta(hours=8))
GB = 10**9
STAMP = "20261228"
START = datetime(2026, 12, 28, 10, 19, 22, 303792, tzinfo=ZONE).timestamp()


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read(stem):
    return json.loads((R / f"{stem}.json").read_bytes())


def local(sec):
    return datetime.fromtimestamp(sec, ZONE).isoformat(timespec="milliseconds")


def ts(value):
    return datetime.fromisoformat(value).timestamp()


def signed(n, frozen):
    tag = f"xml{n}_months18"
    file = R / f"{tag}_storage.json"
    pin = sha(file)
    stamp = file.stat().st_mtime
    if str(n) in frozen:
        saved = frozen[str(n)]
        assert saved["sha256"] == pin and abs(ts(saved["utc"]) - stamp) < .001
        stamp = ts(saved["utc"])
    entries = read(f"{tag}_storage")
    assert [e["host"] for e in entries] == ["gpu04", "gpu05", "gpu04"]
    projection = read(tag)
    assert projection["archive_count"] == n and not projection["sample_drawn"]
    for i, entry in enumerate(entries):
        role = "catalog" if i < 2 else "evidence"
        ack = json.loads((P / "logs" / f"{entry['host']}_{tag}_{role}.json").read_bytes())
        assert all(ack[k] == v for k, v in entry.items())
        if role == "catalog":
            assert ack["hashes"] == {f"phase2_20261225/routing/{stem}.json": sha(R / f"{stem}.json")
                                     for stem in (tag, "catalog_" + tag)}
        else:
            assert ack["hashes"] == {f"phase2_20261225/population/{tag}.parquet": projection["opening_sha256"]}
    out = dict(end=n, signed=local(stamp), signed_seconds=stamp, storage_sha256=pin,
               projection_bytes=entries[-1]["bytes"], revisions=projection["counts"]["total"])
    review = R / f"review_status{n}.json"
    if review.exists():
        obj = read(review.stem)
        assert obj["continuous"] == n and not obj["sample_drawn"]
        out.update(review_seconds=review.stat().st_mtime, review_sha256=sha(review),
                   checked=obj["bodies"]["text_checked"], candidates=obj["rows"],
                   missing=obj["bodies"]["not_covered"], fixed_disputes=obj["fixed_2348"]["unresolved"],
                   review_queue=obj["all_queues"])
    return out


def measure(end):
    # 588 -> 612 crosses a long interruption and 1332 -> 1356 a queue stop.
    # Retain both intervals, but report continuous windows separately.
    times = read("receipt_timing1356")
    stages = {x["end"]: x for x in times["batches"]}
    signed_at = {n: signed(n, times["signed"]) for n in range(348, end + 1, 24)}
    log = (P / "logs" / "resume1908a28.out").read_text("utf8", errors="replace").splitlines()
    for n in range(372, end + 1, 24):
        prior, current = signed_at[n - 24], signed_at[n]
        tag = f"ranges_{n - 23}_{n}"
        batch, proof = read(tag), read(tag + "_progress")
        assert [x["job"] for x in batch] == [f"p{i}" for i in range(n - 23, n + 1)]
        assert proof["verified"] == len(batch) == 24 and not proof["remaining"] and not proof["failures"]
        assert current["revisions"] - prior["revisions"] == proof["counts"]["total"]
        sec = current["signed_seconds"] - prior["signed_seconds"]
        assert sec > 0
        current.update(interval_seconds=sec, source_bytes=sum(x["bytes"] for x in batch),
                       plan_sha256=sha(R / f"{tag}.json"), proof_sha256=sha(R / f"{tag}_progress.json"))
        if n in stages or n > 1356:
            if n in stages:
                dispatch = ts(stages[n]["dispatch"])
                unique = ts(stages[n]["verified_ids"])
                assert abs(stages[n]["seconds_between_receipts"] - sec) < .002
            else:
                dispatch, = [ts(s.split()[0]) for s in log if re.fullmatch(
                    rf"\S+ dispatch {n-23} {n} workers_per_host \d+", s)]
                count = read(f"xml{n}_months18")["counts"]["opening_rows"]
                unique, = [ts(s.split()[0]) for s in log if re.fullmatch(
                    rf"\S+ verified all revisions( via ledger)? {count}", s)]
            ready = ts(proof["utc"])
            phases = [dispatch - prior["signed_seconds"], ready - dispatch,
                      unique - ready, current["signed_seconds"] - unique]
            assert min(phases) > 0 and abs(sum(phases) - sec) < .01
            current["phase_seconds"] = dict(zip(("before_dispatch", "dispatch_to_proof",
                                                "proof_to_unique", "unique_to_storage"), phases))
            markers = [(P / "raw" / (item["file"] + ".meta")) for item in batch]
            if all(m.exists() for m in markers):
                meta = [json.loads(m.read_bytes()) for m in markers]
                assert all(m["sha256"]==i["sha256"] and m["file"]==i["file"]
                           for m,i in zip(meta,batch,strict=True))
                last = max(ts(m["utc"]) for m in meta)
                assert last <= dispatch
                current["last_local_source_vs_previous_receipt_s"] = last - prior["signed_seconds"]
    return signed_at


def window(data, prior, last):
    span = [data[n] for n in range(prior + 24, last + 1, 24)]
    secs = [x["interval_seconds"] for x in span]
    seconds = sum(secs)
    gb = sum(x["source_bytes"] for x in span) / GB
    result = dict(prior=prior, end=last, batches=len(span), start=data[prior]["signed"],
                  finish=data[last]["signed"], seconds=seconds, minutes_per_batch=mean(secs)/60,
                  median_minutes=median(secs)/60, min_minutes=min(secs)/60, max_minutes=max(secs)/60,
                  source_gb=gb, seconds_per_gb=seconds/gb, gb_per_hour=gb*3600/seconds,
                  archives_per_hour=(last-prior)*3600/seconds,
                  revisions_per_second=(data[last]["revisions"]-data[prior]["revisions"])/seconds)
    if all("phase_seconds" in x for x in span):
        result["mean_phase_seconds"] = {k:mean(x["phase_seconds"][k] for x in span)
                                        for k in span[0]["phase_seconds"]}
        source = [x["last_local_source_vs_previous_receipt_s"] for x in span
                  if "last_local_source_vs_previous_receipt_s" in x]
        result.update(source_ready_before_prior_receipt=sum(t <= 0 for t in source),
                      source_markers_complete=len(source))
    if "checked" in data[last] and "checked" in data[prior]:
        # The time of a data upload and the time of the reviewed page counts differ.
        duration = data[last]["review_seconds"] - data[prior]["review_seconds"]
        gain = data[last]["checked"]-data[prior]["checked"]
        assert duration > 0
        result.update(checked_delta=gain, review_seconds=duration,
                      net_checked_per_review_hour=gain*3600/duration, net_checked_per_batch=gain/len(span))
    return result


def stock(end):
    with (R / "annual_archive_routes.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    inventory = {r["file"]:r for r in rows}
    assert len(inventory) == len(rows) == 3449
    assert sum(int(r["source_bytes"]) for r in rows) == read("annual_archive_summary")["bytes_all"]
    cat = read(f"catalog_xml{end}_months18")
    split = set(cat["revision_pieces_pending"])
    integrated = {r["file"] for r in cat["routes"]}
    assert len(integrated) == end+2
    upcoming = [item for start in range(end+1, 1909, 24)
                for item in read(f"ranges_{start}_{start+23}")]
    queued = {r["file"] for r in upcoming}
    assert len(queued) == len(upcoming) == 1908-end and not (queued & integrated)
    assert all(inventory[x["file"]]["sha256"] == x["sha256"] and
               int(inventory[x["file"]]["source_bytes"]) == x["bytes"] for x in upcoming)
    totals = {}
    already = []
    for row in rows:
        name = row["file"]
        if row["kind"] == "revision_piece":
            group = "pieces"
        else:
            assert row["kind"] == "range"
            common = sorted(pid for pid in split if int(row["start_page"]) <= pid <= int(row["end_page"]))
            if name in integrated:
                group = "stored"
                already.extend(common)
            elif common:
                group = "overlap"
            elif name in queued:
                group = "queued"
            else:
                group = "outside_queue"
        part = totals.setdefault(group, Counter())
        part["files"] += 1
        part["bytes"] += int(row["source_bytes"])
        if group in ("queued","outside_queue","overlap","pieces"):
            location = P / "raw" / name
            if location.is_file() and location.stat().st_size == int(row["source_bytes"]):
                part["staged_bytes_by_size"] += location.stat().st_size
    assert totals["stored"]["files"] == len(integrated) and totals["queued"]["files"] == len(queued)
    return dict(groups=totals, split_pages=len(split), overlapping_page_ids_in_stored=already,
                inventory_sha256=sha(R/"annual_archive_routes.csv"))


def estimate(data, phases, remaining, end):
    groups = remaining["groups"]
    recent = phases["night_late"]["minutes_per_batch"]*60
    morning = phases["morning_steady"]["minutes_per_batch"]*60
    cost = phases["morning_steady"]["mean_phase_seconds"]
    growing = cost["proof_to_unique"] + cost["unique_to_storage"]
    # Estimate growth without assuming that all future ranges contain many active pages.
    growth = (data[1332]["projection_bytes"]-data[1044]["projection_bytes"])/12
    initial = data[end]["projection_bytes"]
    output = {}
    for group, kinds in [("to_1908", ["queued"]), ("all_independent", ["queued", "outside_queue"])]:
        files = sum(groups[k]["files"] for k in kinds)
        cycles = ceil(files/24)
        raw = sum(groups[k]["bytes"] for k in kinds)
        staged = sum(groups[k]["staged_bytes_by_size"] for k in kinds)
        cumulative = sum(initial + growth*i for i in range(1,cycles+1))
        costs = dict(at_night_rate=recent*cycles, at_morning_rate=morning*cycles,
                     if_merge_scales_with_snapshot=(morning-growing)*cycles + growing*cumulative/initial)
        output[group] = dict(files=files, cycles=cycles, final_partial_count=files%24,
                             hours_from_receipt={k:v/3600 for k,v in costs.items()},
                             finish_if_continuous={k:local(data[end]["signed_seconds"]+v) for k,v in costs.items()},
                             residual_raw_gb=(raw-staged)/GB, raw_plus_same_size_snapshots_gb=(raw-staged+initial*cycles)/GB,
                             raw_plus_growing_snapshots_gb=(raw-staged+cumulative)/GB)
    free = shutil.disk_usage(P).free
    output.update(current_storage_free_gb=free/GB, after_download_reserve_gb=free/GB-230,
                  growth_per_cycle_gb=growth/GB,
                  excluded="new queue pauses, split or overlapping archives, restarts, quality review tail and release")
    return output


def run(end):
    data = measure(end)
    caps = {"dec26":(348,588), "old_evening":(612,660), "transition":(660,756),
            "input_stalls":(756,900), "late_first":(900,1044), "late_second":(1044,1332),
            "night_late":(900,1332), "full_night":(612,1332), "morning_steady":(1356,end)}
    phases = {name:window(data, *bounds) for name,bounds in caps.items()}
    stock_data = stock(end)
    launch = data[1356]["signed_seconds"] - START
    launch_review = data[1356]["review_seconds"] - START
    rates = {key:phases[key]["net_checked_per_review_hour"] for key in ("dec26","night_late","full_night")}
    return dict(as_of=datetime.now(ZONE).isoformat(), through=end, windows=phases,
                compared_to_dec26={k:v/rates["dec26"] for k,v in rates.items() if k!="dec26"},
                morning_first_launch_at=local(START),morning_first_launch_seconds=launch,
                morning_first_review_seconds=launch_review,
                morning_first_checked_per_hour=(data[1356]["checked"]-data[1332]["checked"])*3600/launch_review,
                morning_first_source_seconds_per_gb=launch*GB/data[1356]["source_bytes"],
                inventory=stock_data, projections=estimate(data,phases,stock_data,end), batches=data,
                script_sha256=sha(Path(__file__)), source_seconds="receipt mtime, checked against timing pins 660..1356",
                review_seconds="separate review_status{n}.json mtime at initial publication on original workstation")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Use assertions")
    cli = argparse.ArgumentParser()
    cli.add_argument("--through", type=int, default=1380, choices=range(1380,1908,24))
    cli.add_argument("--save", action="store_true")
    args = cli.parse_args()
    obj = run(args.through)
    if args.save:
        dest = R/f"estimate_history_{STAMP}_{args.through}.json"
        with dest.open("x",encoding="utf8") as handle:
            json.dump(obj,handle,indent=2)
    print(json.dumps({k:v for k,v in obj.items() if k!="batches"},indent=2))
