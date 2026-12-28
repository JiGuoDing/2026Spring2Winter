"""核对第一章正式自主执行的计时。只读归档，标准输出为 CSV。"""
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "docs/operations/exp3_formal_20261220_1553"
APP = ROOT / "dataset/darp_eval/exp3_multiscene"
ARMS = {"DARP": "按需局部重执行", "DepGraph-Strong": "增强依赖图",
        "DepGraph-Base": "基本依赖图", "Full-Reexec": "完整重执行"}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_archive():
    hashes = {name: h for h, name in (line.split("  ", 1) for line in
              (BASE/"SHA256SUMS.txt").read_text(encoding="utf-8-sig").splitlines() if line)}
    for name in ["tables/tasks.csv", "evidence/receipts.zip", "evidence/source.zip",
                 "logs/server_requests.jsonl"]:
        assert sha(BASE/name) == hashes[name], name
    with (BASE/"tables/tasks.csv").open(encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["phase"] == "autonomous"]
    ref = {(r["event"], int(r["round"]), r["arm"]): r for r in rows}
    assert len(rows) == len(ref) == 18*4*4
    assert {r["backend"] for r in rows} == {"scale"}
    return ref


def details(t, r, logged, used):
    timing = t["timing"]
    turns = timing["inference"]
    calls = timing["gpu04"]
    assert all(x["cached_tokens"] == 0 for x in turns)
    assert abs(sum(x["latency_ms"] for x in turns)-float(r["model_ms"])) < 0.1
    assert abs(timing["wall_ms"]-float(r["wall_ms"])) < 0.1
    # 基本依赖图可能在读取表结构之前就已发起检索。
    assert Counter(x["tool"] for x in calls) == Counter(
        schema=int(r["schema"]), sql=int(r["sql"]), rag=int(r["rag"]))
    assert int(r["schema"]) == 1 and len(calls) == 1+int(r["calls"])
    for x in calls:
        assert x["id"] not in used
        used.add(x["id"])
        y = logged[x["id"]]
        assert x["tool"] == y["tool"] and abs(x["service_ms"]-y["service_ms"]) < 0.1
    q = [x for x in calls if x["tool"] == "rag"]
    assert len(q) == int(r["rag"]) and len(calls)-len(q)-1 == int(r["sql"])
    assert all(0 <= x["rerank_ms"] <= x["service_ms"]+0.1 for x in q)
    temps = [timing[k] for k in ("wall_ms", "model_client_ms", "schema_server_ms",
             "sql_server_ms", "rag_server_ms", "transport_and_codec_ms", "local_residual_ms")]
    assert abs(temps[0]-sum(temps[1:])) < 0.1
    # 重排是检索的子项，含输入整理和筛选。不可再与检索用时相加。
    return [*temps, sum(x["rerank_ms"] for x in q), len(turns), int(r["sql"]), len(q),
            int(not q), int(r["dual"] != "True")]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ref = check_archive()
    server = [json.loads(l) for l in (BASE/"logs/server_requests.jsonl").read_text(
              encoding="utf-8-sig").splitlines() if l]
    logged = {x["id"]: x for x in server}
    assert len(logged) == len(server)
    groups, used = defaultdict(list), set()
    with ZipFile(BASE/"evidence/receipts.zip") as a:
        lock = json.loads(a.read("formal-autonomous-scale/lock.json"))
        assert lock["status"]["service_sha"] == sha(APP/"gpu04_service.py")
        assert lock["status"]["executor_sha"] == sha(ROOT/"dataset/db/executor.py")
        assert lock["endpoint"]["sources"]["scaled_retrieval.py"] == sha(APP/"scaled_retrieval.py")
        for event in sorted({k[0] for k in ref}):
            ok = all(ref[event,i,arm]["dual"] == "True" for i in range(1,5) for arm in ARMS)
            for i in range(1,5):
                folder = f"formal-autonomous-scale/{event}_r{i}/"
                file = json.loads(a.read(folder+"accepted.json"))["file"]
                rows = json.loads(a.read(folder+file))["rows"]
                assert Counter(x["arm"] for x in rows) == Counter(ARMS.keys())
                for x in rows:
                    arm = x["arm"]
                    item = details(x["target"], ref[event,i,arm], logged, used)
                    for which in ("全部", "共同通过" if ok else "其余", event):
                        groups[arm,which].append(item)
    out = csv.writer(sys.stdout, lineterminator="\n")
    out.writerow(["组别","范围","执行次数","交付秒","模型请求秒","读取表结构秒","统计秒","检索秒",
                  "远端工具传输与编解码秒","其余本地秒","其中重排秒","模型轮数","统计次数","检索次数",
                  "未实际检索的执行次数","本组未通过次数","重排占检索百分比","重排占交付百分比","模型请求占交付百分比"])
    for arm in ARMS:
        assert len(groups[arm,"共同通过"]) == 52 and len(groups[arm,"其余"]) == 20
        for name in ("全部","共同通过","其余",*(f"E{i:02}" for i in range(1,19))):
            records = groups[arm,name]
            total = list(map(sum,zip(*records)))
            pct = lambda x,y: round(x/y*100,4) if y else ""
            out.writerow([ARMS[arm], name, len(records), *(round(x/1000,5) for x in total[:8]),
                          *total[8:], pct(total[7],total[4]), pct(total[7],total[0]), pct(total[1],total[0])])


if __name__ == "__main__":
    main()
