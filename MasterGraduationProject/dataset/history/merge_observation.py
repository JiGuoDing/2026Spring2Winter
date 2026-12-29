"""Compare fixed historical receipts through 2028. No SSH or raw archive reads."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median


if not __debug__:
    raise RuntimeError("Evidence checks require assertions")

ROOT = Path(__file__).resolve().parent
R = ROOT / "results"
LOG = ROOT / "private" / "logs"
OUTPUT = R / "merge_observation_2028.json"
WINDOWS = {
    "adjacent_old": range(1812, 1909, 24),
    "prior_12_workers": range(1788, 1885, 24),
    "earlier_12_workers": range(1668, 1765, 24),
    "first_remote": range(1932, 2029, 24),
}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def result(key):
    return read(R / (key + ".json"))


def elapsed(a, b):
    first, last = map(datetime.fromisoformat, (a, b))
    assert first.tzinfo and last.tzinfo and last >= first
    return round((last - first).total_seconds(), 6)


def log_prefix(stem, suffix):
    # The running queues append to these files. Pin only the completed prefix.
    lines = []
    h = sha256()
    with (LOG / (stem + ".out")).open("rb") as stream:
        for raw in stream:
            h.update(raw)
            line = raw.decode("utf8", errors="replace").strip()
            lines.append(line)
            if line.endswith(suffix):
                return lines, dict(lines=len(lines), sha256=h.hexdigest())
    raise ValueError(f"Missing completed log prefix in {stem}")


def event(lines, text):
    line, = [s for s in lines if text in s]
    return line.split()[0]


def verify_files(n, stamps, plan):
    """Bind each volume to its source receipt, and both catalogs to the same metadata."""
    tag = f"xml{n}_months18"
    assert stamps[str(n)]["sha256"] == digest(R / (tag + "_storage.json"))
    meta = result(tag)
    stored = result(tag + "_storage")
    assert [r["host"] for r in stored] == ["gpu04", "gpu05", "gpu04"]
    hashes = {"phase2_20261225/routing/" + name: digest(R / name)
              for name in (tag + ".json", "catalog_" + tag + ".json")}
    receipt_hash = sha256()
    for i, marker in enumerate(stored):
        suffix = "catalog" if i < 2 else "evidence"
        path = LOG / f"{marker['host']}_{tag}_{suffix}.json"
        ack = read(path)
        receipt_hash.update(bytes.fromhex(digest(path)))
        assert all(ack[k] == v for k, v in marker.items())
        expected = hashes if i < 2 else {f"phase2_20261225/population/{tag}.parquet": meta["opening_sha256"]}
        assert ack["hashes"] == expected and marker["files"] == len(expected)
    source = 0
    for item in plan:
        path = LOG / f"{item['host']}_source_{item['job']}.json"
        signed = read(path)
        receipt_hash.update(bytes.fromhex(digest(path)))
        assert signed["host"] == item["host"] and signed["files"] == 2
        assert signed["hashes"]["phase2_20261225/inputs/" + item["file"]] == item["sha256"]
        assert signed["bytes"] >= item["bytes"]
        source += signed["bytes"]
    return meta, ack, sum(m["bytes"] for m in stored[:2]), source, receipt_hash.hexdigest()


def remote_stats(n, meta, ack, progress, log):
    m = result(f"remote_merge{n}")
    inputs = m["inputs"]
    assert not (inputs["shadow"] or m["sample_drawn"] or m["draw_allowed"])
    assert m["n"] == inputs["end"] == n and m["ack"] == ack
    assert m["binding"] == sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert inputs["queue"] == digest(R / f"ranges_{n-23}_{n}.json")
    previous = result(f"xml{n-24}_months18")
    reread = result(f"mergeaudit{n}")["report"]
    assert inputs["prior"] == previous["opening_sha256"] == reread["inputs"]["old"]
    assert m["opening_sha256"] == meta["opening_sha256"] == reread["inputs"]["new"]
    assert m["opening_ids"] == meta["opening_ids"] == reread["total"]
    assert m["opening_rows"] == meta["counts"]["opening_rows"] == reread["opening_rows"]
    assert m["added"] == m["opening_ids"] - previous["opening_ids"] == reread["added"]
    assert m["opening_groups"] == meta["opening_groups"] and m["bytes"] == ack["bytes"]
    assert len(m["checked"]) == 4 and sum(r[0] for r in m["checked"]) == m["opening_ids"]
    assert all(r[1:] == [0, 0, 0] for r in m["checked"])
    assert [r[:4] for r in inputs["inputs"]] == reread["inputs"]["pieces"]
    assert sum(r[3] for r in inputs["inputs"]) == progress["counts"]["opening_rows"]
    done = event(log, f" remote merge {n} shadow False recovered False elapsed ")
    assert elapsed(m["finished"], done) < 1
    return m


def observation(n, timing, stamps, logs):
    first = n - 23
    tag = f"ranges_{first}_{n}"
    plan, progress = result(tag), result(tag + "_progress")
    assert progress["verified"] == len(plan) == 24 and not progress["failures"] and not progress["remaining"]
    assert set(progress["jobs"]) == {r["job"] for r in plan} == {f"p{i}" for i in range(first, n+1)}
    check, prior = result(f"history_checkpoint{n}"), result(f"history_checkpoint{n-24}")
    stats = check["stats"]
    assert stats["through"] == n and not stats["release"]
    assert all(digest(R / (key + ".json")) == value for key, value in check["pins"].items())
    assert stats["batch_volumes"] == Counter(r["host"] for r in plan)
    assert stats["body_delta"] == stats["body_checked"] - prior["stats"]["body_checked"]
    assert stats["body_checked"] == result(f"review_status{n}")["bodies"]["text_checked"]
    meta, ack, catalogs, sources, pin = verify_files(n, stamps, plan)
    assert timing["opening_rows"] == meta["counts"]["opening_rows"]
    assert timing["revisions"] == progress["counts"]["total"]
    assert timing["all_proofs"] == progress["utc"]
    new = n > 1908
    log, coverage, opening = logs[new]
    dispatch = event(log, f" dispatch {first} {n} workers_per_host {timing['workers']}")
    marker = event(log, f" verified all revisions via ledger {timing['opening_rows']}")
    assert dispatch == timing["dispatch"] and marker == timing["verified_ids"]
    prior_signed, signed = [stamps[str(i)]["utc"] for i in (n-24, n)]
    assert elapsed(signed, event(log, f" published {n}")) < 1
    start, finish = event(coverage, f"_compareframe{n}.txt"), event(coverage, f"_adjudicate{n}.txt")
    proof = progress["utc"]
    durations = dict(
        receipt_interval=elapsed(prior_signed, signed), pre_dispatch=elapsed(prior_signed, dispatch),
        dispatch_to_proofs=elapsed(dispatch, proof), proofs_to_receipt=elapsed(proof, signed),
        proofs_to_ledger=elapsed(proof, marker), ledger_to_receipt=elapsed(marker, signed),
        independent_interval=elapsed(prior["stats"]["utc"], stats["utc"]),
        independent_lag=elapsed(signed, stats["utc"]),
        projection_lag=elapsed(signed, event(opening, f" verified projection {n} ")),
        compareframe_to_adjudicate=elapsed(start, finish))
    for field, key in (("receipt_interval","between_receipts"), ("pre_dispatch","pre_dispatch"),
                       ("dispatch_to_proofs","dispatch_proofs"), ("proofs_to_ledger","proofs_to_unique"),
                       ("ledger_to_receipt","unique_to_receipt")):
        assert abs(durations[field] - timing["seconds_" + key]) < .001
    if new:
        m = remote_stats(n, meta, ack, progress, log)
        payload = m["stdin_bytes"]
        durations.update(local_prepare=m["local_prepare_seconds"], merge_client=m["client_seconds"],
                         server=m["server_seconds"], after_merge=elapsed(m["finished"], signed),
                         **m["seconds"])
        assert abs(durations["proofs_to_ledger"] - durations["local_prepare"]) < 1
    else:
        payload = ack["bytes"]
        durations["evidence_send_to_receipt"] = elapsed(event(log, f" xml{n}_months18_evidence population/"), signed)
    volumes = dict(archives=sum(r["bytes"] for r in plan), source_with_metadata=sources,
                   catalogs=catalogs, evidence_file=ack["bytes"], merge_input=payload,
                   merge_and_catalogs=payload+catalogs, source_and_publication=sources+payload+catalogs,
                   raw_text=progress["counts"]["raw_text"], packed_text=progress["counts"]["packed_text"])
    counts = dict(revisions=timing["revisions"], opening_rows=progress["counts"]["opening_rows"],
                  net_checked_pages=stats["body_delta"])
    return dict(end=n, workers_per_host=timing["workers"], dispatch_utc=dispatch, last_proof_utc=proof,
                ledger_utc=marker, receipt_utc=signed, independent_utc=stats["utc"],
                seconds=durations, bytes=volumes, counts=counts,
                checkpoint_sha256=digest(R / f"history_checkpoint{n}.json"), receipt_set_sha256=pin)


def summarize(batch):
    assert len(batch) == 5
    out = dict(ends=[r["end"] for r in batch], workers_per_host=[r["workers_per_host"] for r in batch])
    for kind in ("seconds", "bytes", "counts"):
        assert all(row[kind].keys() == batch[0][kind].keys() for row in batch)
        out[kind] = {}
        for key in batch[0][kind]:
            vals = [row[kind][key] for row in batch]
            out[kind][key] = dict(total=round(sum(vals), 6), mean=round(mean(vals), 6), median=median(vals))
    out["volumes_per_hour"] = {
        key: round(24*3600/out["seconds"][key]["mean"], 3)
        for key in ("receipt_interval", "independent_interval")}
    return out


def build():
    times = result("receipt_timing2028")
    by_end = {row["end"]: row for row in times["batches"]}
    logs, pins = {}, {}
    for fresh, end, code, variant in ((False,1908,1908,"b28"), (True,2028,2484,"a28")):
        logs[fresh] = []
        pages = result(f"xml{end}_months18")["opening_ids"]
        for stem, target in ((f"resume{code}a28", f" published {end}"),
                             (f"check{code}{variant}", f"_adjudicate{end}.txt"),
                             (f"opening{code}{variant}", f"verified projection {end} {pages}")):
            lines, pins[stem] = log_prefix(stem, target)
            logs[fresh].append(lines)
    data = {n: observation(n, by_end[n], times["signed"], logs) for n in sorted(set().union(*WINDOWS.values()))}
    groups = {name: summarize([data[n] for n in ends]) for name, ends in WINDOWS.items()}
    new = groups["first_remote"]
    assert all(w == 12 for name in ("first_remote","prior_12_workers","earlier_12_workers")
               for w in groups[name]["workers_per_host"])
    assert groups["adjacent_old"]["workers_per_host"] == [12, 12, 12, 12, 6]
    changes = {}
    for name, old in groups.items():
        if name == "first_remote":
            continue
        changes[name] = {
            kind: {k: round(100*(new[kind][k]["total"]/v["total"]-1), 4)
                   for k,v in old[kind].items() if k in new[kind]}
            for kind in ("seconds", "bytes", "counts")}
    return dict(
        through=2028, script_sha256=digest(Path(__file__)), timing_sha256=digest(R/"receipt_timing2028.json"),
        log_prefix_sha256=pins,
        windows=groups, first_remote_vs_old_percent_change=changes, batches=list(data.values()),
        interpretation=[
            "每批 24 包。首次五个正式远端批次固定与紧邻五批、最近同为每机 12 线程的五批、更早连续五批比较。窗口有交集，不能算独立重复。",
            "从上一份本地三签时间至当批三签作为整批间隔。末包指第 24 份凭证到齐，未必是编号最大的包。",
            "原时间文件的 verified_ids_scope 对新批描述有误。verified_ids 是本机修订唯一性检查结束，远端合并在该时刻之后执行。原始文件未改。",
            "整批间隔等于派发前、派发至凭证齐、凭证齐至三签三项之和。merge_client 已含本地准备和服务端处理，子项不可重复相加。",
            "独立复核采用 history_checkpoint.stats.utc。复核与下一批并行，间隔包含等待上游，不能叠加到每批签收时间。compareframe 至 adjudicate 含同秒证据重扫和后续核验。",
            "旧批合并输入按整张证据文件计，新批按标准输入计，含程序、压缩 TSV 和同秒证据。目录计两份。含原分卷的口径按归档归属批次计，预取可早于派发。",
            "字节为应用层成功载荷，不含 SSH 封装、重传、回程与其他核查。远端仍落盘整表。旧批发送至签收含校验，新批服务端计时含读入，不能分离纯网络耗时。",
            "1908 批每机 6 个工作线程，其他批每机 12 个。输入规模、主机负载及磁盘条件不同。观察性差异不能归因为单一机制或外推到全部建设时间。",
            "原件签收摘要按双机目录、整表、24 份原件签收顺序拼接各 JSON 的二进制 SHA-256，再取 SHA-256。仅核对本地凭证，未重读远端原件、正文和快照。",
        ])


if __name__ == "__main__":
    report = build()
    if OUTPUT.exists():
        assert read(OUTPUT) == report, "Previous observation differs"
    else:
        with OUTPUT.open("x", encoding="utf8", newline="\n") as stream:
            json.dump(report, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    print("Verified 2028", report["first_remote_vs_old_percent_change"]["adjacent_old"])
