"""按工具批次核对第一章已归档自主执行，不请求服务。标准输出为 UTF-8 CSV。
从项目根目录用 python -B 运行。依赖上一份证据目录中的原始调用归属核验。
"""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "资源池总量与会话份额_动机证据_2026-12-28"))
from check_turn_visibility import FORMAL, observe

ARMS = ("Full-Reexec", "DepGraph-Strong", "DARP")
NAMES = ("完整重执行", "增强依赖图", "按需局部重执行")
TOL_MS = 0.1  # 对毫秒计时值的舍入留余量，不代表对系统噪声的估计。


def signature(target):
    """不比较随机的工具调用标识。比较动作、词元数和最后文本。"""
    turns = []
    for t in target["timing"]["inference"]:
        actions = [x["function"] for x in t["choice"]["message"].get("tool_calls") or []]
        turns.append((t["prompt"], t["generated"],
                      [(f["name"], json.loads(f["arguments"])) for f in actions]))
    return turns, target["answer_text"]


def read_groups():
    files = dict(line.split("  ", 1)[::-1] for line in
                 (FORMAL / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines() if line)
    for name in ("tables/tasks.csv", "evidence/receipts.zip", "evidence/source.zip"):
        assert hashlib.sha256((FORMAL / name).read_bytes()).hexdigest() == files[name]
    with (FORMAL / "tables/tasks.csv").open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["phase"] == "autonomous"]
    groups = {}
    for r in rows:
        g = groups.setdefault((r["event"], int(r["round"])), {})
        assert r["arm"] not in g and r["dual"] in ("True", "False")
        g[r["arm"]] = r
    assert len(groups) == 72 and all(len(g) == 4 for g in groups.values())
    return groups


def main():
    labels = {code: title for title, code in re.findall(
        r"^\| ([^|\n]+?) (E\d\d) \|", (FORMAL / "events.md").read_text(encoding="utf-8-sig"), re.M)}
    groups = read_groups()
    assert set(groups) == {(code, i) for code in labels for i in range(1, 5)}
    passed = {c: all(r["dual"] == "True" for i in range(1, 5)
                     for r in groups[c, i].values()) for c in labels}
    patterns, results = {}, []
    with ZipFile(FORMAL / "evidence/receipts.zip") as archive:
        for (code, repeat), rows in sorted(groups.items()):
            prefix = f"formal-autonomous-scale/{code}_r{repeat}/"
            name = json.loads(archive.read(prefix + "accepted.json"))["file"]
            targets = {r["arm"]: r["target"] for r in json.loads(archive.read(prefix + name))["rows"]}
            current = targets["DARP"]
            turns = current["timing"]["inference"]
            batches, residual = [], []
            for arm in ARMS:
                t = targets[arm]
                assert signature(t) == signature(current)
                assert t["log"]["before_planning"] == {"rag_executed": 0, "sql_executed": 0}
                timing = t["timing"]
                backend = timing["gpu04"]
                assert backend[0]["tool"] == "schema"
                assert all(x["tool"] in ("sql", "rag") for x in backend[1:])
                remainder = timing["wall_ms"] - sum(x["latency_ms"] for x in timing["inference"])
                remainder -= sum(x["client_ms"] for x in backend)
                assert remainder >= 0 and abs(remainder - timing["local_residual_ms"]) < TOL_MS
                residual.append(remainder)
                batches.append(list(observe(t, rows[arm])))
            pattern = []
            for batch in zip(*batches, strict=True):
                (k, n), = {(b[0], b[1]) for b in batch}
                counts, times = [], []
                for _, _, calls, *_ in batch:
                    counts.append(tuple(sum(kind == t for kind, _ in calls) for t in ("sql", "rag")))
                    times.append(sum(ms for _, ms in calls))
                pattern.append((k, n, counts))
                delta = times[1] - times[2]
                results.append([labels[code], code, repeat, k, int(passed[code]), turns[k-1]["generated"],
                                n, turns[k]["prompt"], turns[k]["generated"],
                                *(v for pair, ms in zip(counts, times) for v in (*pair, round(ms, 4))),
                                round(residual[1], 4), round(residual[2], 4),
                                round(delta - residual[2] - TOL_MS, 4),
                                round(delta + residual[1] + TOL_MS, 4),
                                len(turns) - k,
                                round(sum(m["latency_ms"] for m in turns[k:]), 4)])
            assert patterns.setdefault(code, pattern) == pattern
    assert len(results) == 140 and sum(passed.values()) == 13
    sys.stdout.reconfigure(encoding="utf-8")
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["事件名称", "归档事件", "重复", "模型轮次", "四组四轮共同通过", "本轮输出词元",
                  "逻辑调用数", "下一轮输入词元", "下一轮输出词元",
                  *(name + s for name in NAMES for s in ("统计实查数", "检索实查数", "实查客户端毫秒")),
                  "增强依赖图整次剩余毫秒", "按需局部重执行整次剩余毫秒",
                  "两组轮间间隔之差下界毫秒_增强减局部", "两组轮间间隔之差上界毫秒_增强减局部",
                  "事后_按需局部重执行本批后模型请求数", "事后_按需局部重执行本批后模型累计客户端毫秒"])
    out.writerows(results)


if __name__ == "__main__":
    main()
