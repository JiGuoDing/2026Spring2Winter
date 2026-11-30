"""M0：基于三套公认第三方公开基准的四层跨请求可复用性实测（零合成循环论证）。

数据来源（全部来自官方 HuggingFace 公开基准，与《第一章数据集选型与实验映射分析》一致）：
  1. vCache SemBenchmark-LMArena (N = 2,000 顺序流): 实测 `resp` 语义等价回答可复用率（ID_Set 真值）
  2. Spider-Dev (EMNLP 2018, N = 1,034, 20 个真实数据库): 实测 `act` / `plan` / `rag` 同库跨请求复用率
  3. BIRD-MiniDev (NeurIPS 2023, N = 500, 11 个复杂企业数据库): 实测高复杂度独立考题下 `plan` / `rag` 复用下界

输出（exp_motivation/results/）：
  m0_real_benchmark_reuse.csv
  m0_real_benchmark_reuse.md
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "data" / "external_benchmarks"
OUT = ROOT / "results"
OUT.mkdir(parents=True, exist_ok=True)

_NON_WORD = re.compile(r"[^\w\s]")
_WS = re.compile(r"\s+")
_TABLE_RE = re.compile(r"\b(?:from|join)\s+[`\"\[]?([a-z_][a-z0-9_]*)[`\"\]]?", re.I)

_PLAN_OPS = (
    "distinct", "count(", "sum(", "avg(", "min(", "max(",
    "join ", "where ", "group by ", "having ", "order by ", "limit ",
    "union ", "intersect ", "except ", "in (select", "between ", "like ",
)


def norm_q(s: str) -> str:
    return _WS.sub(" ", _NON_WORD.sub("", str(s).lower())).strip()


def norm_sql(s: str) -> str:
    return _WS.sub(" ", str(s).strip().rstrip(";")).lower()


def plan_op_template(s: str) -> tuple[str, ...]:
    padded = " " + norm_sql(s) + " "
    ops = [op.strip() for op in _PLAN_OPS if op in padded]
    return tuple(ops) if ops else ("simple_select",)


def sql_tables(s: str) -> tuple[str, ...]:
    s = norm_sql(s)
    tbls = {m.lower() for m in _TABLE_RE.findall(s) if m.lower() != "select"}
    return tuple(sorted(tbls))


def analyze_vcache(name: str, records: list[dict], id_col: str) -> dict:
    n = len(records)
    seen_q: set[str] = set()
    seen_cls: set[str] = set()
    r_q = r_cls = 0
    for row in records:
        q = norm_q(row["prompt"])
        c = str(row[id_col])
        if q in seen_q:
            r_q += 1
        seen_q.add(q)
        if c in seen_cls:
            r_cls += 1
        seen_cls.add(c)
    return {
        "benchmark": name,
        "n_queries": n,
        "n_databases": 0,
        "resp_exact_q_pct": round(100.0 * r_q / n, 2),
        "resp_semantic_pct": round(100.0 * r_cls / n, 2),
        "act_exact_sql_pct": "",
        "plan_op_template_pct": "",
        "rag_table_set_pct": "",
    }


def analyze_sql_bench(name: str, records: list[dict], q_col: str, sql_col: str, db_col: str) -> dict:
    n = len(records)
    dbs = {str(r[db_col]) for r in records}
    seen_q: set[tuple[str, str]] = set()
    seen_sql: set[tuple[str, str]] = set()
    seen_plan: set[tuple[str, tuple[str, ...]]] = set()
    seen_tbl: set[tuple[str, tuple[str, ...]]] = set()
    r_q = r_sql = r_plan = r_tbl = 0

    for row in records:
        db = str(row[db_col])
        qk = (db, norm_q(row[q_col]))
        sk = (db, norm_sql(row[sql_col]))
        pk = (db, plan_op_template(row[sql_col]))
        tk = (db, sql_tables(row[sql_col]))

        if qk in seen_q:
            r_q += 1
        seen_q.add(qk)
        if sk in seen_sql:
            r_sql += 1
        seen_sql.add(sk)
        if pk in seen_plan:
            r_plan += 1
        seen_plan.add(pk)
        if tk in seen_tbl:
            r_tbl += 1
        seen_tbl.add(tk)

    return {
        "benchmark": name,
        "n_queries": n,
        "n_databases": len(dbs),
        "resp_exact_q_pct": round(100.0 * r_q / n, 2),
        "resp_semantic_pct": "",
        "act_exact_sql_pct": round(100.0 * r_sql / n, 2),
        "plan_op_template_pct": round(100.0 * r_plan / n, 2),
        "rag_table_set_pct": round(100.0 * r_tbl / n, 2),
    }


def main() -> int:
    vc_lm = json.loads((EXT / "vcache_lmarena_2000.json").read_text(encoding="utf-8"))
    sp_val = json.loads((EXT / "spider_val.json").read_text(encoding="utf-8"))
    bird = json.loads((EXT / "bird_mini_dev_sqlite.json").read_text(encoding="utf-8"))

    rows = [
        analyze_vcache("vCache-LMArena", vc_lm, "ID_Set"),
        analyze_sql_bench("Spider-Dev", sp_val, "question", "query", "db_id"),
        analyze_sql_bench("BIRD-MiniDev", bird, "question", "SQL", "db_id"),
    ]

    with (OUT / "m0_real_benchmark_reuse.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    lines = [
        "# M0 公开真实基准的四层跨请求可复用性实测（vCache / Spider / BIRD）",
        "",
        "| 公开基准 | 请求数 | 精确问句 | 语义等价回答 (`resp`) | 精确取数 SQL (`act`) | 算子计划模板 (`plan`) | 表模式检索 (`rag`) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        fmt = lambda v: f"{float(v):.1f}%" if v != "" else "—"
        lines.append(
            f"| **{r['benchmark']}** | {r['n_queries']:,} | {fmt(r['resp_exact_q_pct'])} | "
            f"{fmt(r['resp_semantic_pct'])} | {fmt(r['act_exact_sql_pct'])} | "
            f"{fmt(r['plan_op_template_pct'])} | {fmt(r['rag_table_set_pct'])} |"
        )
    (OUT / "m0_real_benchmark_reuse.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
