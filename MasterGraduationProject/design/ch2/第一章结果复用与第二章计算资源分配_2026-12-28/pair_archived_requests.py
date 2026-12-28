"""逐请求配对第一章表 1-6 所用的归档仿真。只读文件，输出 CSV 至标准输出。"""
import csv
import gzip
import hashlib
import io
from pathlib import Path
import sys

DATA = Path(__file__).resolve().parents[3] / "sim/results/result_key_v2_20261221"
METHODS = ("unified_lru_v5", "unified_gdsf_combined")
HASHES = {s: h for h, s in (line.split("  ", 1) for line in
          (DATA/"SHA256SUMS").read_text(encoding="utf-8-sig").splitlines() if line)}


def verified(path):
    raw = (DATA / path).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == HASHES[path], path
    if path.endswith(".gz"):
        raw = gzip.decompress(raw)
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))


def read_stream(summary, stream, env, method):
    path = f"runs/{stream}__{env}__main__{method}.csv.gz"
    result = {}
    for r in verified(path):
        key = (stream, r["req_id"])
        assert key not in result and r["kind"] in {"miss", "semantic", "exact"}
        answer = int(r["kind"] == "miss")
        plan, act, rag, unsafe = (int(r[k]) for k in ("plan", "act", "rag", "unsafe"))
        assert answer == (float(r["resp_ms"]) > 0)
        assert not (answer and unsafe) and (answer or not (plan or act or rag))
        result[key] = (answer, plan, act, rag, unsafe)
    ref = summary[stream, env, method]
    assert len(result) == int(ref["n"]) == 15000
    assert list(map(sum, zip(*result.values()))) == [
        int(ref[k]) for k in ("resp", "plan", "sql", "rag", "unsafe_reuses")]
    return result


def counts(items):
    return [len(items), *(sum(r[i] for r in items) for i in range(5)),
            sum(r[2]+r[3] > 0 for r in items), sum(r[2]+r[3] for r in items)]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    out = csv.writer(sys.stdout, lineterminator="\n")
    labels = ["请求", "重新生成", "重新规划", "统计", "检索", "误用", "有外部访问的请求", "外部访问次数"]
    out.writerow(["表达", "成本", "配对范围", *(m+k for m in ("统一池LRU_", "分摊与选择性淘汰GDSF_")
                   for k in labels), "两方规划次数不同的请求", "外部访问增加的请求", "外部访问减少的请求"])
    for name, first, file in (("标准", 4, "original.csv"), ("多样", 7, "independent.csv")):
        summary = {(r["stream"], r["env"], r["method"]): r for r in verified(file)
                   if r["case"] == "main"}
        for env, cost in (("normal", "常规"), ("heavy", "高成本")):
            rows = []
            for i in range(first, first+3):
                a, b = (read_stream(summary, f"v1_test_{i}", env, m) for m in METHODS)
                assert a.keys() == b.keys()
                rows.extend((a[k], b[k]) for k in a)
            assert len(rows) == 45000
            for label, group in [
                ("全部", rows),
                ("双方均未误用", [(a,b) for a,b in rows if not (a[4] or b[4])]),
                ("双方均重生成", [(a,b) for a,b in rows if a[0] and b[0]]),
                ("仅统一池LRU重生成", [(a,b) for a,b in rows if a[0] and not b[0]]),
                ("仅分摊与选择性淘汰GDSF重生成", [(a,b) for a,b in rows if b[0] and not a[0]]),
                ("双方均直接复用", [(a,b) for a,b in rows if not (a[0] or b[0])])]:
                x, y = zip(*group)
                delta = [b[2]+b[3]-a[2]-a[3] for a,b in group]
                out.writerow([name, cost, label, *counts(x), *counts(y),
                              sum(a[1] != b[1] for a,b in group),
                              sum(d>0 for d in delta), sum(d<0 for d in delta)])


if __name__ == "__main__":
    main()
