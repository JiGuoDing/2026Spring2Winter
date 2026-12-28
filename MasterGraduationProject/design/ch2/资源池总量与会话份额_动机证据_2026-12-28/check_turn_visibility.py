"""复核第一章已有自主执行收据。仅输出描述性 CSV，不启动服务或实验。
从项目根目录运行 python -B <本文件>。所有耗时均为客户端计时，单位毫秒。
每行定位在本轮工具处理完毕、下一轮模型请求发出时。右侧的下一轮信息仅供事后核对。
"""
import csv
import re
import sys
from collections import Counter
from zipfile import ZipFile

from recount_ch1 import FORMAL, read_event


def observe(target, summary):
    turns = target["timing"]["inference"]
    order = target["log"]["ordering"]
    logical = [len(turn["choice"]["message"].get("tool_calls") or []) for turn in turns]
    assert Counter(x["turn"] for x in order) == {
        i: n for i, n in enumerate(logical, 1) if n
    }
    actual = [[] for _ in turns]
    raw = [x for x in target["timing"]["gpu04"] if x["tool"] in ("sql", "rag")]
    by_id = {x["id"]: x for x in raw}
    assert len(raw) == len(by_id) == int(summary["calls"])
    for step in target["trace"]:
        if not step["calls"]:
            continue
        match, = (x for x in order if x["step"] == step["step"] and not x["wait"])
        for key in step["calls"]:
            item = by_id.pop(key)
            assert item["tool"] == step["kind"]
            actual[match["turn"] - 1].append((item["tool"], item["client_ms"]))
    assert not by_id
    assert logical[-1] == 0
    for i, count in enumerate(logical):
        if not count:
            continue
        yield (i + 1, count, actual[i], turns[i + 1]["latency_ms"],
               logical[i + 1], actual[i + 1])


def timed(calls, tool):
    return "|".join(str(t) for kind, t in calls if kind == tool)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with (FORMAL / "tables/tasks.csv").open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f)
                if r["phase"] == "autonomous" and r["arm"] == "DARP"]
    labels = {code: title for title, code in re.findall(
        r"^\| ([^|\n]+?) (E\d\d) \|", (FORMAL / "events.md").read_text(encoding="utf-8-sig"), re.M)}
    results, patterns, rounds = [], {}, set()
    with ZipFile(FORMAL / "evidence/receipts.zip") as archive:
        for row in rows:
            code, repeat = row["event"], int(row["round"])
            assert (code, repeat) not in rounds
            rounds.add((code, repeat))
            signature = []
            for k, n, cur, latency, m, after in observe(read_event(archive, code, repeat), row):
                signature.append((k, n, [t for t, _ in cur], m, [t for t, _ in after], row["dual"]))
                results.append([labels[code], code, repeat, k, n, len(cur), timed(cur, "sql"),
                                timed(cur, "rag"), latency, m, len(after), timed(after, "sql"),
                                timed(after, "rag"), row["dual"]])
            assert patterns.setdefault(code, signature) == signature
    assert len(patterns) == 18 and rounds == {(c, i) for c in patterns for i in range(1, 5)}
    assert len(results) == 140
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["事件名称", "归档事件", "重复", "刚结束工具处理的模型轮次", "本轮逻辑调用数",
                  "本轮实查次数", "本轮统计毫秒", "本轮检索毫秒", "事后_下一模型请求毫秒",
                  "事后_下一轮逻辑调用数", "事后_下一轮实查次数", "事后_下一轮统计毫秒",
                  "事后_下一轮检索毫秒", "事后_原评阅双通过"])
    out.writerows(sorted(results, key=lambda x: (x[1], x[2], x[3])))


if __name__ == "__main__":
    main()
