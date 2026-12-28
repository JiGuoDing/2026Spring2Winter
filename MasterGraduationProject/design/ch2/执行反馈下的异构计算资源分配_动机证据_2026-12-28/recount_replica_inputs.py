"""复核历史模型请求与统一数据的到达时刻。只读本地文件，不发起模型或工具请求。"""
from bisect import bisect_right
from collections import Counter
from datetime import datetime
import gzip
import json
from statistics import median
import sys
from zipfile import ZipFile

from session_time_breakdown import APP, ARMS, BASE, ROOT, check_archive, sha


def model_requests():
    ref = check_archive()
    counts, turns = Counter(), []
    with ZipFile(BASE / "evidence/receipts.zip") as archive:
        for event, rep in sorted({(e, r) for e, r, arm in ref}):
            folder = f"formal-autonomous-scale/{event}_r{rep}/"
            name = json.loads(archive.read(folder + "accepted.json"))["file"]
            rows = json.loads(archive.read(folder + name))["rows"]
            assert Counter(r["arm"] for r in rows) == Counter(ARMS.keys())
            for row in rows:
                calls = row["target"]["timing"]["inference"]
                counts[len(calls)] += 1
                turns.extend(calls)
    assert len(ref) == sum(counts.values())
    assert all(not t["cached_tokens"] and not t["thinking"] for t in turns)
    sizes = [t["prompt"] + t["generated"] for t in turns]
    print("双卡正式自主执行次数、按推理轮数计数、请求总数", len(ref), dict(counts), len(turns))
    print("最长输入、最长实际总长度、超过 8192 的次数",
          max(t["prompt"] for t in turns), max(sizes), sum(n > 8192 for n in sizes))
    print("声明输出上限、输入加声明输出的最大值",
          sorted({t["max_tokens"] for t in turns}), max(t["prompt"] + t["max_tokens"] for t in turns))


def arrivals():
    folder = ROOT / "dataset/history/results/scale_feb_v5"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    path = folder / "requests.jsonl.gz"
    assert sha(path) == manifest["files"][path.name]
    with gzip.open(path, "rt", encoding="utf-8") as f:
        times = sorted(datetime.fromisoformat(json.loads(line)["at"].replace("Z", "+00:00"))
                       .timestamp() for line in f)
    assert len(times) == manifest["count"]
    print("业务请求数、相邻到达间隔中位数（秒）",
          len(times), median(b - a for a, b in zip(times, times[1:])))
    print("窗口秒数、最多到达数、窗口内至少有五条到达的请求数、占比")
    for span in (10, 30, 60):
        # 每条到达各计一次。区间 (t-span, t] 包含自己和所有同一时间戳的请求。
        sizes = [bisect_right(times, t) - bisect_right(times, t - span) for t in times]
        n = sum(v >= 5 for v in sizes)
        print(span, max(sizes), n, f"{n / len(times):.2%}")


def historical_runs():
    for name in ("live_162_gemma12b", "live_162_gemma26b_fp8"):
        path = APP / "runs" / name / "runs.jsonl"
        rows = [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines()]
        assert len({(r["arm"], r["event_id"], r["round"]) for r in rows}) == len(rows) == 162
        print(name, "记录数、模型调用、记录有前缀命中的执行次数、评分版本", len(rows),
              sum(r["llm_calls"] for r in rows), sum(r["cached_tokens"] > 0 for r in rows),
              {r.get("scorer_version") for r in rows})


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    historical_runs()
    model_requests()
    arrivals()
