"""Rebuild the paper data from ordered observations and independent reference runs."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import math
import re
from pathlib import Path
from statistics import fmean
from urllib.parse import unquote

from .run_v5_gdsf import FORMAL, OUT, POLICIES
from .unified_byte_scheduler import _pct

ROOT = FORMAL.parents[2]
PILOT = ROOT / "design/research/实验二_GDSF场景改造验证_2026-12-15"
ARCHIVE = ROOT / "design/archive/第五版路径估值基线_2026-12-15"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def reference(r, path):
    stream, policy = r["stream"], r["policy"]
    if policy == "unified_lru_v5":
        with (FORMAL / "exp2_summary.csv").open(encoding="utf-8-sig") as f:
            old, = [x for x in csv.DictReader(f) if x["stream"] == stream and x["policy"] == policy]
        current = {**r, **r["calls"], **r["scheduler_mgmt"],
                   **{f"final_{k}_bytes": v for k, v in r["final_pool_bytes"].items()}}
        for k, v in old.items():
            if k not in ("stream", "policy", "mgmt_overhead_ms_total", "shadow_audit_overhead_ms_total"):
                check(float(v) == current[k], (path, k))
    elif policy.startswith("unified_gdsf_"):
        mode = policy.split("_")[-1]
        prior = PILOT / "test" / f"{stream}_{mode}.json"
        old = read_json(prior)
        check(gzip.decompress(prior.with_suffix(".csv.gz").read_bytes()) ==
              gzip.decompress(path.with_suffix(".csv.gz").read_bytes()), (path, "request trace"))
        for k, v in old.items():
            if k in ("policy", "simulator_switch"):
                continue
            if k in ("gdsf_checks", "scheduler_mgmt"):
                for field, value in v.items():
                    if field not in ("hit_extra_ms", "mgmt_overhead_ms_total"):
                        actual = r[k]["clocks"]["all"] if field == "final_clock" else r[k][field]
                        check(value == actual, (path, k, field))
            else:
                check(r[k] == v, (path, k))
        if mode != "residual":
            stages = read_json(PILOT / f"{stream}_stages.json")[mode]
            c = stages["calls"]
            check(c["join"] + c["nested_agg"] == r["calls"]["act_calls"]
                  and c["resp"] == r["calls"]["resp_llm_calls"]
                  and c["plan"] == r["calls"]["plan_llm_calls"]
                  and math.isclose(sum(stages["elapsed_s"].values()) * 1000, r["fg_sum_ms"]), path)


def load_one(directory, stream, policy, lock):
    path = directory / f"{stream}_{policy}.json"
    r = read_json(path)
    check((r["stream"], r["policy"], r["n_requests"], r["updates"], r["seed"], r["slo_ms"],
           r["shadow_enabled"]) == (stream, policy, 15000, 200, 42, 6738.67, False), path)
    check(sum(r["final_pool_bytes"].values()) == r["final_total_bytes"] <= r["peak_total_bytes"]
          <= r["budget_bytes"] == lock["budget_bytes"] == 1064695, path)
    for k, limit in lock["fixed_pool_quotas_bytes"].items():
        cap = limit if policy.startswith("fixed_") else r["budget_bytes"]
        check(0 <= r["final_pool_bytes"][k] <= r["peak_pool_bytes"][k] <= cap, (path, k))
    with gzip.open(path.with_suffix(".csv.gz"), "rt", encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    check(len(rows) == 15000 and all(int(v["stream_index"]) == i for i, v in enumerate(rows)), path)
    lat = [float(v["fg_ms"]) for v in rows]
    bad = sum(int(v["unsafe"]) for v in rows)
    good = sum(int(v["correct"]) for v in rows)
    check(math.fsum(lat) == r["fg_sum_ms"] and round(fmean(lat), 2) == r["fg_mean_ms"]
          and round(_pct(lat, 95), 2) == r["fg_p95_ms"] and round(_pct(lat, 50), 2) == r["fg_p50_ms"]
          and round(100 * good / len(rows), 3) == r["accuracy_pct"]
          and round(100 * bad / len(rows), 4) == r["unsafe_reuse_rate_pct"]
          and r["known_stale_hit_rate_pct"] == 0
          and sum(v["response"] == "miss" for v in rows) == r["calls"]["resp_llm_calls"], path)
    reference(r, path)
    return r, lat, bad, good


def collect(directory=OUT):
    lock = read_json(FORMAL / "v5_budget_lock.json")
    check(sum(lock["fixed_pool_quotas_bytes"].values()) == lock["budget_bytes"], "quota sum")
    result = []
    for policy in POLICIES:
        group = [load_one(directory, f"v1_test_{i}", policy, lock) for i in (4, 5, 6)]
        for items in ([[x] for x in group] + [group]):
            runs, times, bad, good = zip(*items)
            ms = [t for ts in times for t in ts]
            n = len(ms)
            result.append(dict(policy=policy, stream="all" if len(items) == 3 else runs[0]["stream"],
                n=n, mean_ms=fmean(ms), pooled_p95=_pct(ms, 95), pooled_p99=_pct(ms, 99),
                avg_stream_p95=fmean(r["fg_p95_ms"] for r in runs),
                correct=sum(good), unsafe=sum(bad), accuracy_pct=100*sum(good)/n, unsafe_pct=100*sum(bad)/n,
                mgmt_ms=sum(r["scheduler_mgmt"]["mgmt_overhead_ms_total"] for r in runs)/n,
                **{k: sum(r["calls"][k] for r in runs) for k in runs[0]["calls"]},
                peak_bytes=max(r["peak_total_bytes"] for r in runs),
                **{f"peak_{k}": max(r["peak_pool_bytes"][k] for r in runs) for k in lock["fixed_pool_quotas_bytes"]},
                **{f"final_{k}_mean": fmean(r["final_pool_bytes"][k] for r in runs) for k in lock["fixed_pool_quotas_bytes"]}))
    return result


def verify(directory=OUT, write=False):
    rows = collect(directory)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    summary = directory / "summary.csv"
    if write:
        with summary.open("x", encoding="utf-8", newline="") as f:
            f.write(buf.getvalue())
    check(summary.read_text(encoding="utf8") == buf.getvalue(), summary)
    return {r["policy"]: r for r in rows if r["stream"] == "all"}


def verify_tables(results, design, milestone):
    """Require the correct label for each row, including the three per-stream averages."""
    labels = {
        "unified_lru_v5": "统一池 LRU",
        "fixed_gdsf_avoided": "固定分区改进 GDSF",
        "unified_gdsf_cover": "覆盖包 GDSF",
        "unified_gdsf_global": "仅改全局均值",
        "unified_gdsf_group": "仅改分组均值",
        "unified_gdsf_residual": "仅改回答成本",
        "unified_gdsf_avoided": "统一池改进 GDSF",
    }
    check(labels.keys() == results.keys(), "unexpected policy set")
    with (OUT / "summary.csv").open(encoding="utf8") as f:
        streams = {(v["policy"], v["stream"]): float(v["mean_ms"]) for v in csv.DictReader(f)}
    for policy, label in labels.items():
        r = results[policy]
        values = [streams[policy, f"v1_test_{i}"] for i in (4, 5, 6)]
        values.extend(r[k] for k in ("mean_ms", "pooled_p95", "pooled_p99"))
        timing = [label, *(f"{v:.2f}" for v in values), f'{r["mgmt_ms"]:.4f}']
        quality = [label, str(r["correct"]), f'{r["accuracy_pct"]:.3f}%', str(r["unsafe"]),
                   f'{r["unsafe_pct"]:.3f}%', *(str(r[k]) for k in
                   ("plan_llm_calls", "rag_calls", "act_calls", "resp_llm_calls"))]
        for doc, cells in ((design, timing), (milestone, timing), (milestone, quality)):
            check(doc.splitlines().count("| " + " | ".join(cells) + " |") == 1, (policy, cells))


def verify_links(doc):
    """Check project-relative Markdown links, source line anchors and footnotes."""
    body = doc.read_text(encoding="utf8")
    for raw in re.findall(r"\[[^\]\n]*\]\(([^)\n]+)\)", body):
        if raw.startswith(("https://", "http://")):
            continue
        name, _, fragment = unquote(raw).partition("#")
        target = (doc.parent / name).resolve() if name else doc
        check(target.exists(), (doc, raw))
        if not fragment:
            continue
        lines = target.read_text(encoding="utf8").splitlines()
        if re.fullmatch(r"L\d+", fragment):
            line = int(fragment[1:])
            check(0 < line <= len(lines) and lines[line-1].strip(), (doc, raw))
        else:
            anchors = {re.sub(r"[^\w -]", "", x.lstrip("# ").lower()).replace(" ", "-")
                       for x in lines if x.startswith("#")}
            check(fragment in anchors, (doc, raw))
    definitions = re.findall(r"^\[\^([^\]\n]+)\]:", body, re.M)
    citations = set(re.findall(r"\[\^([^\]\n]+)\](?!:)", body))
    check(len(definitions) == len(citations) and set(definitions) == citations, (doc, "footnotes"))


def verify_documents(current, files):
    handoff = (ROOT / "SESSION_HANDOFF.md").read_text(encoding="utf8")
    inventory = re.findall(r"^\| \[[^\]]+\]\(([^)]+)\) \| [^|]+ \| `([0-9A-F]{64})` \|$", handoff, re.M)
    required = {"sim/gdsf.py", "sim/run_v5_gdsf.py", "sim/audit_v5_gdsf.py", "sim/plot_v5_gdsf.py",
                "sim/plot_v5_retention.py", "sim/tests/test_v5_gdsf.py", "sim/results/v5_gdsf/summary.csv",
                "sim/results/v5_gdsf/SHA256SUMS", (ARCHIVE / "SHA256SUMS").relative_to(ROOT).as_posix(),
                "design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md"}
    check(len(inventory) == len(required) and dict(inventory).keys() == required, "handoff supplement")
    for rel, sha in inventory:
        check(hashlib.sha256((ROOT / rel).read_bytes()).hexdigest().upper() == sha, ("handoff", rel))
        if rel != "sim/results/v5_gdsf/SHA256SUMS":
            check(rel in files, ("unlisted", rel))
    thesis = ROOT / "thesis/ch1/第一章_改后初稿_第五版.md"
    design = ROOT / "design/research/第五版第一章_实验设计_2026-12-11.md"
    milestone = ROOT / "design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md"
    for doc in (thesis, design, milestone, ROOT / "README.md", ROOT / "SESSION_HANDOFF.md",
                ROOT / "design/current/README.md", ROOT / "design/archive/README.md", ARCHIVE / "说明.md"):
        verify_links(doc)
    chapter = thesis.read_text(encoding="utf8")
    section = chapter.split("### 1.4.3 ")[1].split("### 1.4.4 ")[0]
    check("未使用改进 GDSF" in chapter.split("### 1.4.4 ")[1], "short-stream boundary")
    check("路径估值" not in section and "更新率折扣" not in section, "outdated attribution")
    for i in range(1, 6):
        check(chapter.count("\\tag{1-" + str(i) + "}") == 1, ("equation", i))
    for stem in ("统一容量留存与按需复用", "异质缓存容量与重算成本对照", "重算成本改造的调用与时延分解"):
        check("figures/" + stem in chapter, stem)
        for ext in ("svg", "png", "pdf"):
            check(f"thesis/ch1/figures/{stem}.{ext}" in files, stem)
    new = current["unified_gdsf_avoided"]
    for name in ("fixed_gdsf_avoided", "unified_gdsf_cover"):
        ref = current[name]
        pct = f'{100 * (1 - new["mean_ms"] / ref["mean_ms"]):.2f}%'
        for doc in (section, chapter.split("## 1.5 本章小结")[1], design.read_text(encoding="utf8"),
                    milestone.read_text(encoding="utf8"), handoff,
                    (ROOT / "README.md").read_text(encoding="utf8")):
            check(pct in doc and "1,064,695" in doc, ("budget or reduction", pct))
        for row in (ref, new):
            for field, fmt in (("mean_ms", ",.2f"), ("unsafe", ","), ("correct", ",")):
                check(format(row[field], fmt) in section, (name, field))
    for name in ("unified_gdsf_cover", "unified_gdsf_avoided"):
        for field, fmt in (("pooled_p95", ",.2f"), ("mgmt_ms", ".4f"), ("act_calls", ",")):
            check(format(current[name][field], fmt) in section, (name, field))
    verify_tables(current, design.read_text(encoding="utf8"), milestone.read_text(encoding="utf8"))
    for path in OUT.glob("*"):
        if path.suffix in (".json", ".gz", ".csv"):
            check(path.relative_to(ROOT).as_posix() in files, path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--write-summary", action="store_true")
    args = parser.parse_args()
    for k, r in verify(args.out, args.write_summary).items():
        print(k, round(r["mean_ms"], 3), r["unsafe"], r["correct"])
    print("PASS 21 runs, 315000 observations, 225000 matched pilot rows, 3 LRU checks")
