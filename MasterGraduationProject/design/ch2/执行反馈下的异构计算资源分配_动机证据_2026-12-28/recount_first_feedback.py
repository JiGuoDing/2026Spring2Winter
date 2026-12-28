"""离线核对第一章自主执行的首轮。输出每个事件、每次重复一行。不发起推理或工具调用。
从任意目录用 Python 3.10+ 运行 python -B recount_first_feedback.py。"""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "资源池总量与会话份额_动机证据_2026-12-28"))
from check_turn_visibility import FORMAL, observe

ARMS = ("DepGraph-Strong", "DARP")


def actions(m):
    return tuple((f["name"], json.loads(f["arguments"]))
                 for tc in m["choice"]["message"]["tool_calls"] for f in [tc["function"]])


def main():
    manifest = dict(line.split("  ", 1)[::-1] for line in
                    (FORMAL / "SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines() if line)
    for name in ("tables/tasks.csv", "evidence/receipts.zip", "evidence/source.zip"):
        assert hashlib.sha256((FORMAL / name).read_bytes()).hexdigest() == manifest[name]
    labels = {code: label for label, code in re.findall(
        r"^\| ([^|\n]+?) (E\d\d) \|", (FORMAL / "events.md").read_text(encoding="utf-8-sig"), re.M)}
    groups = {}
    with (FORMAL / "tables/tasks.csv").open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["phase"] == "autonomous":
                group = groups.setdefault((r["event"], int(r["round"])), {})
                assert r["arm"] not in group
                group[r["arm"]] = r
    assert set(groups) == {(c, r) for c in labels for r in range(1, 5)}
    assert len(groups) == 72 and all(len(g) == 4 for g in groups.values())
    passed = {c for c in labels if all(row["dual"] == "True" for r in range(1, 5)
                                      for row in groups[c, r].values())}
    assert len(passed) == 13
    results, stable, refund_calls = [], {}, None
    with ZipFile(FORMAL / "evidence/receipts.zip") as a:
        for (code, rep), group in sorted(groups.items()):
            p = f"formal-autonomous-scale/{code}_r{rep}/"
            chosen = json.loads(a.read(p + "accepted.json"))["file"]
            targets = {r["arm"]: r["target"] for r in json.loads(a.read(p + chosen))["rows"]}
            left, right = (targets[arm]["timing"]["inference"][0] for arm in ARMS)
            # input_hash 只覆盖首两条消息。工具参数解析后对比，排除随机调用编号。
            assert left["input_hash"] == right["input_hash"] and left["input_hash"]
            assert (left["prompt"], left["generated"], actions(left)) == (
                right["prompt"], right["generated"], actions(right))
            if code in ("E04", "E05", "E06"):
                if refund_calls is None:
                    refund_calls = actions(right)
                assert actions(right) == refund_calls
            row = [labels[code], code, rep, int(code in passed), right["prompt"], right["generated"],
                   len(actions(right)), right["input_hash"]]
            structure = []
            for arm in ARMS:
                t = targets[arm]
                assert t["log"]["before_planning"] == {"rag_executed": 0, "sql_executed": 0}
                k, n, calls, *_ = next(observe(t, group[arm]))
                assert k == 1 and n == len(actions(right))
                pending = sorted(kind + "/" + step for kind, ids in t["marked"].items() for step in ids)
                actual = tuple(kind for kind, _ in calls)
                structure.append((pending, actual))
                wait = sum(ms for _, ms in calls)
                residual = t["timing"]["local_residual_ms"]
                assert residual >= 0
                row.extend(["|".join(pending), len(pending), actual.count("rag"), actual.count("sql"),
                            len(actual), round(wait, 4), round(wait + residual + 0.1, 4),
                            t["timing"]["inference"][1]["prompt"]])
            # 四次重复只描述同一结构的波动，不当成四倍独立事件。
            assert stable.setdefault(code, structure) == structure
            results.append(row)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["事件", "归档事件", "重复", "四组四轮共同通过", "首轮输入词元", "首轮输出词元",
                  "首轮逻辑调用数", "两组首轮消息摘要",
                  *(name + suffix for name in ("增强依赖图_", "按需局部重执行_")
                    for suffix in ("推理前待核验条目", "待核验总数", "首轮实查检索", "首轮实查统计",
                                   "首轮实查总数", "首轮远端客户端毫秒", "轮间间隔保守上界毫秒",
                                   "第二轮输入词元"))])
    out.writerows(results)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
