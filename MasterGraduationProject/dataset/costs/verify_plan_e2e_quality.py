"""端到端 Text-to-SQL 质量验证脚本（思路 1 质量无损实证）。

在 plan_adapt_30 同一批 30 条复杂 nested_agg 请求上，在完全相同的在线数据库目录、
SQLite 约定与在线 RAG 检索上下文下，比较 4 组方案生成 SQL 并在真实快照
（v0/v1/v2.sqlite）上执行后的客观准确率：

  - Arm A (full_plan)              : 模型从头生成的 plan_text（参照基线）
  - Arm B (slot_bind)              : 思路 1 本地槽位绑定计划（含命中子集 n=25 与全 30 题纯绑定/端到端）
  - Arm C (no_plan)                : 无计划直接生成 SQL（验证 plan 阶段本身是否有效）
  - Arm D (unintercepted_mismatch) : 旧 plan_adapt_30 中 24 组结构错配的源任务计划（负对照：验证门控必要性）

用法：
  python dataset/costs/verify_plan_e2e_quality.py --model-slot gemma-4-26b-a4b --workers 4 --resume
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from common import io  # noqa: E402
from costs.plan_slot_binding import (  # noqa: E402
    abstract_plan_template,
    bind_and_validate,
    extract_plan_slots,
    project_online_request,
)
from db import compare as db_compare  # noqa: E402
from db import executor as db_executor  # noqa: E402

MODELS_DIR = ROOT / "embeddings" / "calibration" / "models"
PA30_BIND_JSONL = ROOT / "costs" / "plan_slot_binding_30.jsonl"
OUT_JSONL = ROOT / "costs" / "plan_e2e_quality_30.jsonl"
OUT_SUMMARY = ROOT / "costs" / "plan_e2e_quality_summary.json"

_RE_SQL_FENCE = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_RE_PLAN_TABLE = re.compile(r"（([a-z0-9_]+)）")


def parse_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip().lstrip("\ufeff")] = v.strip().strip('"').strip("'")
    return out


def extract_sql_from_text(text: str) -> str:
    """从模型自由输出中稳健提取单条只读 SQL（支持 ```sql 围栏与纯文本）。"""
    if not text:
        return ""
    s = text.strip()
    m = _RE_SQL_FENCE.search(s)
    if m:
        candidate = m.group(1).strip()
    else:
        # 寻找首个 WITH 或 SELECT 开头位置
        m2 = re.search(r"\b(WITH|SELECT)\b", s, flags=re.IGNORECASE)
        candidate = s[m2.start():].strip() if m2 else s
    # 剥离尾部分号及之后的多余解释说明
    if ";" in candidate:
        candidate = candidate.split(";", 1)[0].strip()
    return candidate


def compare_values_only(gold_res: dict[str, Any], pred_res: dict[str, Any], *, ordered: bool = False) -> dict[str, Any]:
    """Spider/BIRD 口径的执行结果值匹配（忽略列别名差异，允许列序置换，严格校验行数与数值 6 位容差）。"""
    if gold_res.get("error") or pred_res.get("error"):
        return {
            "equal": False,
            "reason": f"execution_error: gold={gold_res.get('error')} pred={pred_res.get('error')}",
        }
    g_rows_raw = gold_res.get("rows") or []
    p_rows_raw = pred_res.get("rows") or []
    if len(g_rows_raw) != len(p_rows_raw):
        return {"equal": False, "reason": f"row_count_mismatch:{len(g_rows_raw)}!={len(p_rows_raw)}"}
    if not g_rows_raw:
        return {"equal": True, "reason": "both_empty"}

    g_ncols = len(g_rows_raw[0])
    p_ncols = len(p_rows_raw[0])
    if g_ncols != p_ncols:
        return {"equal": False, "reason": f"col_count_mismatch:{g_ncols}!={p_ncols}"}

    g_norm = [tuple(db_compare.normalize_value(v) for v in row) for row in g_rows_raw]
    p_norm = [tuple(db_compare.normalize_value(v) for v in row) for row in p_rows_raw]

    perms = [tuple(range(g_ncols))] if g_ncols > 5 else list(itertools.permutations(range(g_ncols)))
    if ordered:
        for perm in perms:
            p_perm = [tuple(row[i] for i in perm) for row in p_norm]
            if p_perm == g_norm:
                return {"equal": True, "reason": "exact_values_ordered"}
        return {"equal": False, "reason": "values_mismatch_ordered"}

    g_counter = Counter(g_norm)
    for perm in perms:
        p_counter = Counter(tuple(row[i] for i in perm) for row in p_norm)
        if p_counter == g_counter:
            return {"equal": True, "reason": "exact_values_multiset"}
    return {"equal": False, "reason": "values_mismatch_multiset"}


def exact_mcnemar_test(left_flags: list[bool], right_flags: list[bool]) -> dict[str, Any]:
    """计算配对二值结果的精确双侧 McNemar 检验（二项分布精确 p 值）。"""
    assert len(left_flags) == len(right_flags)
    both_pass = sum(1 for a, b in zip(left_flags, right_flags) if a and b)
    both_fail = sum(1 for a, b in zip(left_flags, right_flags) if not a and not b)
    left_only = sum(1 for a, b in zip(left_flags, right_flags) if a and not b)
    right_only = sum(1 for a, b in zip(left_flags, right_flags) if not a and b)
    n_disc = left_only + right_only
    if n_disc == 0:
        p_val = 1.0
    else:
        k = min(left_only, right_only)
        tail = sum(math.comb(n_disc, i) for i in range(0, k + 1)) / (2 ** n_disc)
        p_val = min(1.0, 2.0 * tail)
    return {
        "n": len(left_flags),
        "both_pass": both_pass,
        "both_fail": both_fail,
        "left_only_pass": left_only,
        "right_only_pass": right_only,
        "discordant_pairs": n_disc,
        "mcnemar_exact_p": round(p_val, 6),
    }


def build_compact_schema_prompt(tables_json: dict[str, Any], pool_json: dict[str, Any]) -> str:
    """构造 100% online_visible 的 60 表紧凑 SQLite Schema 与 plan_id 表映射（供全部 Arm 共享前缀缓存）。"""
    plan_to_table: dict[str, str] = {}
    for p in pool_json["plans"]:
        if len(p["steps"]) >= 2:
            m = _RE_PLAN_TABLE.search(p["steps"][1])
            if m:
                plan_to_table[p["plan_id"]] = m.group(1)

    table_lines: list[str] = []
    for tb in tables_json["tables"]:
        cols = ", ".join(f"{f['name']}:{f['type']}" for f in tb["fields"])
        table_lines.append(f"- {tb['name']} [{tb['kind']}] ({cols})")

    plan_map_str = ", ".join(f"{k}={v}" for k, v in sorted(plan_to_table.items()))

    return (
        "你是企业 SQLite 只读取数 SQL 生成助手。请严格根据给定的数据库表结构、检索口径证据与执行计划，"
        "生成一条可直接执行的只读 SQLite SELECT/WITH 语句，只输出 ```sql ... ``` 代码块，不要附加多余解释。\n\n"
        "【SQLite 通用表结构与口径规范】\n"
        "1. 日期键 date_key 为 YYYYMMDD 整数（例如 2024-02-01 至 2024-02-29 写作 date_key BETWEEN 20240201 AND 20240229）；"
        "仅按月分组时才连接 dim_date d ON f.date_key = d.date_key，月份取 substr(d.name, 1, 7)。\n"
        "2. 维表连接只用单一主键等值连接：f.customer_key = dim_customer.customer_id；f.store_key = dim_store.store_id；"
        "f.channel_key = dim_channel.channel_id；f.product_key = dim_product.product_id；f.date_key = dim_date.date_key。"
        "切勿在维表 ON 条件中额外追加 date_key 相等条件。\n"
        "3. dim_customer 与 dim_store 已直接包含 region_code 字段，dim_channel 已直接包含 channel_code 字段；"
        "切勿额外 JOIN dim_region（dim_region.region_code 非唯一，关联会导致汇总值放大 50 倍）。\n"
        "4. 过滤字段：剔除作废行 -> is_deleted = 0；人民币记账口径 -> currency_code = 'CNY'；状态码 xxx -> status_code = 'xxx'。\n"
        "5. 数值聚合用 ROUND(..., 2)（占比保留 4 位小数用 ROUND(..., 4)）；窗口排名输出名次列（RANK() 或 ROW_NUMBER() OVER (...)）；"
        "环比用 LAG(...) OVER (ORDER BY month_label)。\n"
        "6. 主表优先根据用户问题的业务实体名称对照下列事实表目录选择；只输出一条 SELECT 或 WITH 只读查询。\n\n"
        f"【plan_id 参考目录】\n{plan_map_str}\n\n"
        "【全部 60 张 SQLite 表结构】\n" + "\n".join(table_lines)
    )


def build_user_prompt(
    req: dict[str, Any],
    rag_context: str,
    plan_block: str | None,
) -> str:
    """构造单请求 User Prompt（仅使用 online_visible 字段，各 Arm 仅 plan_block 不同）。"""
    safe_req = project_online_request(req)
    snap = safe_req["snapshot"]["index"] if isinstance(safe_req.get("snapshot"), dict) else safe_req.get("snapshot")
    parts = [
        f"用户问题：{safe_req['query_text']}",
        f"元数据：domain={safe_req['domain']}, plan_id={safe_req['plan_id']}, act_key={safe_req['act_key']}, snapshot={snap}, permission={safe_req['permission']}",
        f"\n【在线检索证据（RAG）】\n{rag_context}",
    ]
    if plan_block is not None:
        parts.append(f"\n【执行计划（请严格遵循以下规划步骤编写 SQL）】\n{plan_block}")
    parts.append("\n请输出最终可执行的 SQLite 只读 SQL（用 ```sql ... ``` 包裹）：")
    return "\n".join(parts)


def chat_call(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int = 2048,
    timeout_s: int = 180,
    max_retries: int = 3,
) -> dict[str, Any]:
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + ("/chat/completions" if url.endswith("/v1") else "/v1/chat/completions")
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.0,
        "max_tokens": max_tokens,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            t0 = time.perf_counter()
            with opener.open(req, timeout=timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = body["choices"][0]
            msg = choice.get("message") or {}
            content = msg.get("content") or ""
            reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
            usage = body.get("usage") or {}
            details = usage.get("prompt_tokens_details") or {}
            return {
                "text": content,
                "reasoning_chars": len(reasoning),
                "finish_reason": choice.get("finish_reason") or "",
                "truncated": (choice.get("finish_reason") == "length"),
                "elapsed_ms": round(elapsed_ms, 3),
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "cached_tokens": int(details.get("cached_tokens", 0) or 0),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
            }
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt < max_retries:
                time.sleep(min(2 ** attempt, 8))
            else:
                raise RuntimeError(f"调用失败({max_retries}次): {type(exc).__name__}: {exc}") from exc
    raise RuntimeError(f"未知错误: {last_err}")


def _load_gpu02_api_key_in_memory() -> str:
    """从 gpu02:~/g4/api.env 仅在内存中读取 VLLM_API_KEY（不打印、不落盘）。"""
    raw = subprocess.check_output(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            "-J",
            "jiguoding@114.212.10.38",
            "jgd@10.0.0.13",
            "bash -lc '. ~/g4/api.env && printf %s \"$VLLM_API_KEY\"'",
        ],
        text=True,
    )
    return raw.strip()


def run_readiness_check(base_url: str, api_key: str, model: str) -> None:
    """三项就绪验证：/health -> /v1/models -> 真实单条 SQL 生成返回非空文本。"""
    root = base_url.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    hdrs = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    with opener.open(urllib.request.Request(f"{root}/health"), timeout=15) as r:
        assert r.status == 200, f"/health 状态异常: {r.status}"
    with opener.open(urllib.request.Request(f"{root}/v1/models", headers=hdrs), timeout=15) as r:
        models = [m["id"] for m in json.loads(r.read().decode("utf-8")).get("data", [])]
        assert model in models, f"/v1/models 未包含 {model}: {models}"
    smoke = chat_call(
        base_url,
        api_key,
        model,
        [{"role": "user", "content": "只输出一条 SQLite 查询：```sql\nSELECT 1 AS ok\n```"}],
        max_tokens=128,
    )
    sql = extract_sql_from_text(smoke["text"])
    assert sql.upper().startswith("SELECT"), f"烟雾生成未返回合法 SQL: {smoke['text']!r}"
    print(f"[Readiness OK] /health=200 | /v1/models={models} | smoke_sql={sql!r} ({smoke['elapsed_ms']:.0f}ms)", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default=str(ROOT / ".env"))
    ap.add_argument("--model-slot", default="gemma-4-26b-a4b")
    ap.add_argument("--model-name", default="")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1")
    ap.add_argument("--gpu02-api-env", action="store_true", help="仅在内存中从 gpu02:~/g4/api.env 读取鉴权密钥")
    ap.add_argument("--smoke-only", action="store_true", help="仅运行三项就绪探测后退出")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    env = parse_env_file(Path(args.env_file))
    base_url = args.base_url or os.environ.get("LLM_BASE_URL") or env.get("LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    if args.gpu02_api_env:
        api_key = _load_gpu02_api_key_in_memory()
    else:
        api_key = os.environ.get("VLLM_API_KEY") or os.environ.get("LLM_API_KEY") or env.get("LLM_API_KEY", "")
    model = args.model_name or args.model_slot

    run_readiness_check(base_url, api_key, model)
    if args.smoke_only:
        return 0

    # 1) 加载数据集与在线 RAG 块
    tables_json = io.read_json(ROOT / "contracts" / "tables.json")
    pool_json = io.read_json(ROOT / "events" / "act_plan_pool.json")
    acts_by_key = {a["act_key"]: a for a in pool_json["acts"]}
    reqs_by_id = {r["req_id"]: r for r in io.read_jsonl(ROOT / "events" / "request_stream.jsonl")}
    tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(ROOT / "tasks" / "tasks.jsonl")}
    pa30_bind = list(io.read_jsonl(PA30_BIND_JSONL))

    mdir = MODELS_DIR / args.model_slot
    main_by_req = {r["req_id"]: r for r in io.read_jsonl(mdir / "main_300.jsonl")}
    old_pa30 = {r["req_id"]: r for r in io.read_jsonl(mdir / "plan_adapt_30.jsonl")}

    chunk_text: dict[tuple[str, int, str], str] = {}
    for doc in io.read_jsonl(ROOT / "events" / "docs_versioned.jsonl"):
        for ch in doc["chunks"]:
            chunk_text[(doc["doc_id"], int(doc["version"]), ch["chunk_id"])] = ch["text"]

    rag_by_req: dict[str, str] = {}
    for row in io.read_jsonl(ROOT / "embeddings" / "calibration" / "rag_rerank_300.jsonl"):
        parts = []
        for ch in row.get("top_chunks", []):
            txt = chunk_text.get((ch["doc_id"], int(ch["version"]), ch["chunk_id"]), "")
            if txt:
                parts.append(f"[{ch['doc_id']}@v{ch['version']}] {txt}")
        rag_by_req[row["req_id"]] = "\n".join(parts)[:2800]

    sys_prompt = build_compact_schema_prompt(tables_json, pool_json)

    # 预先构造全部 (domain, query_pattern) 的通用模板，以便对 5 条冷启动样本也评测纯 slot_bind 质量
    all_tpl_by_key: dict[tuple[str, str], Any] = {}
    for r in reqs_by_id.values():
        if "plan" not in r["obj_types"]:
            continue
        sl = extract_plan_slots(r)
        k = (sl.domain, sl.query_pattern)
        if k not in all_tpl_by_key:
            tpl = abstract_plan_template(project_online_request(r), main_by_req.get(r["req_id"], {}).get("plan_text", ""), slots=sl)
            if tpl is not None:
                all_tpl_by_key[k] = tpl

    # 2) 构建任务列表（4 个 Arm）
    jobs: list[dict[str, Any]] = []
    for row in pa30_bind:
        rid = row["req_id"]
        tid = row["task_id"]
        req = reqs_by_id[rid]
        snap = req["snapshot"]["index"]
        full_plan_txt = main_by_req[rid]["plan_text"]

        # Arm A: full_plan
        jobs.append({
            "job_id": f"{rid}::full_plan",
            "arm": "full_plan",
            "req_id": rid,
            "task_id": tid,
            "snapshot": snap,
            "cache_hit_in_chronological_30": row["reused"],
            "plan_block": full_plan_txt,
        })

        # Arm B: slot_bind（命中 25 条直接用时间序 bound_steps；5 条冷启动也生成 bound_steps 供全 30 题纯绑定质量对比）
        if row["reused"] and row["bound_steps"]:
            bind_txt = "\n".join(row["bound_steps"])
        else:
            sl = extract_plan_slots(project_online_request(req))
            res = bind_and_validate(all_tpl_by_key[(sl.domain, sl.query_pattern)], project_online_request(req), acts_by_key)
            assert res.ok
            bind_txt = "\n".join(res.bound_steps)
        jobs.append({
            "job_id": f"{rid}::slot_bind",
            "arm": "slot_bind",
            "req_id": rid,
            "task_id": tid,
            "snapshot": snap,
            "cache_hit_in_chronological_30": row["reused"],
            "plan_block": bind_txt,
        })

        # Arm C: no_plan
        jobs.append({
            "job_id": f"{rid}::no_plan",
            "arm": "no_plan",
            "req_id": rid,
            "task_id": tid,
            "snapshot": snap,
            "cache_hit_in_chronological_30": row["reused"],
            "plan_block": None,
        })

        # Arm D: unintercepted_mismatch（仅对旧 plan_adapt_30 中 24 条结构错配样本）
        src_rid = old_pa30[rid]["template_src_req_id"]
        src_pat = extract_plan_slots(reqs_by_id[src_rid]).query_pattern
        tgt_pat = extract_plan_slots(req).query_pattern
        if src_pat != tgt_pat:
            jobs.append({
                "job_id": f"{rid}::unintercepted_mismatch",
                "arm": "unintercepted_mismatch",
                "req_id": rid,
                "task_id": tid,
                "snapshot": snap,
                "cache_hit_in_chronological_30": False,
                "mismatch_src_req_id": src_rid,
                "mismatch_src_pattern": src_pat,
                "target_pattern": tgt_pat,
                "plan_block": main_by_req[src_rid]["plan_text"],
            })

    # 3) 断点恢复
    existing: dict[str, dict[str, Any]] = {}
    if args.resume and OUT_JSONL.is_file():
        for rec in io.read_jsonl(OUT_JSONL):
            existing[rec["job_id"]] = rec
    todo = [j for j in jobs if j["job_id"] not in existing]
    print(f"[Plan E2E SQL Verify] model={model} | 总任务 {len(jobs)}，已完成 {len(existing)}，待跑 {len(todo)}（workers={args.workers}）", flush=True)

    # 预计算每条 (snapshot, task_id) 的 gold_sql 真实执行结果
    gold_exec_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for row in pa30_bind:
        rid, tid = row["req_id"], row["task_id"]
        snap = reqs_by_id[rid]["snapshot"]["index"]
        key = (snap, tid)
        if key not in gold_exec_cache:
            g_res = db_executor.execute(snap, tasks_by_id[tid]["gold_sql"])
            assert not g_res.get("error"), f"gold_sql 执行失败: {tid} {g_res}"
            gold_exec_cache[key] = g_res

    lock = threading.Lock()
    done_cnt = len(existing)

    def _run_one(job: dict[str, Any]) -> dict[str, Any]:
        rid = job["req_id"]
        tid = job["task_id"]
        snap = job["snapshot"]
        req = reqs_by_id[rid]
        user_prompt = build_user_prompt(req, rag_by_req.get(rid, ""), job["plan_block"])
        msgs = [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ]
        call = chat_call(base_url, api_key, model, msgs, max_tokens=args.max_tokens)
        pred_sql = extract_sql_from_text(call["text"])
        pred_res = db_executor.execute(snap, pred_sql)
        gold_res = gold_exec_cache[(snap, tid)]

        exec_ok = (pred_res.get("error") is None) and (len(pred_res.get("rows") or []) > 0)
        val_cmp = compare_values_only(gold_res, pred_res, ordered=False)
        strict_cmp = db_compare.compare(gold_res, pred_res, ordered=False)

        return {
            "job_id": job["job_id"],
            "arm": job["arm"],
            "req_id": rid,
            "task_id": tid,
            "snapshot": snap,
            "query_pattern": extract_plan_slots(req).query_pattern,
            "cache_hit_in_chronological_30": job["cache_hit_in_chronological_30"],
            "llm_elapsed_ms": call["elapsed_ms"],
            "prompt_tokens": call["prompt_tokens"],
            "cached_tokens": call["cached_tokens"],
            "completion_tokens": call["completion_tokens"],
            "truncated": call["truncated"],
            "pred_sql": pred_sql,
            "exec_error": pred_res.get("error"),
            "exec_ok": exec_ok,
            "pred_row_count": len(pred_res.get("rows") or []),
            "gold_row_count": len(gold_res.get("rows") or []),
            "ex_value_match": bool(val_cmp["equal"]),
            "ex_value_reason": val_cmp["reason"],
            "ex_strict_match": bool(strict_cmp["equal"]),
            "ex_strict_reason": strict_cmp["reason"],
        }

    if todo:
        mode = "a" if (args.resume and existing) else "w"
        with OUT_JSONL.open(mode, encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = {ex.submit(_run_one, j): j["job_id"] for j in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["job_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 15 == 0 or done_cnt == len(jobs):
                            print(
                                f"  [{done_cnt:3d}/{len(jobs)}] {rec['job_id']:32s} | "
                                f"exec={rec['exec_ok']} ex_val={rec['ex_value_match']} "
                                f"ms={rec['llm_elapsed_ms']:.0f} cached={rec['cached_tokens']}",
                                flush=True,
                            )

    # 4) 汇总四组指标与 McNemar 配对检验
    ordered_recs = [existing[j["job_id"]] for j in jobs]
    by_arm: dict[str, dict[str, dict[str, Any]]] = {}
    for r in ordered_recs:
        by_arm.setdefault(r["arm"], {})[r["req_id"]] = r

    pa30_ids = [row["req_id"] for row in pa30_bind]
    hit25_ids = [row["req_id"] for row in pa30_bind if row["reused"]]
    mismatch24_ids = [j["req_id"] for j in jobs if j["arm"] == "unintercepted_mismatch"]

    def _arm_stats(arm: str, rids: list[str]) -> dict[str, Any]:
        sub = [by_arm[arm][rid] for rid in rids]
        n = len(sub)
        exec_ok = sum(1 for r in sub if r["exec_ok"])
        ex_val = sum(1 for r in sub if r["ex_value_match"])
        ex_str = sum(1 for r in sub if r["ex_strict_match"])
        ms = [r["llm_elapsed_ms"] for r in sub]
        ctok = [r["completion_tokens"] for r in sub]
        cached = [r["cached_tokens"] for r in sub]
        reasons = Counter(r["ex_value_reason"] for r in sub if not r["ex_value_match"])
        return {
            "n": n,
            "exec_success_cnt": exec_ok,
            "exec_success_rate_pct": round(100.0 * exec_ok / n, 2) if n else 0.0,
            "ex_value_pass_cnt": ex_val,
            "ex_value_acc_pct": round(100.0 * ex_val / n, 2) if n else 0.0,
            "ex_strict_pass_cnt": ex_str,
            "ex_strict_acc_pct": round(100.0 * ex_str / n, 2) if n else 0.0,
            "sql_gen_mean_ms": round(statistics.fmean(ms), 1) if ms else 0.0,
            "sql_gen_mean_completion_tokens": round(statistics.fmean(ctok), 1) if ctok else 0.0,
            "mean_prefix_cached_tokens": round(statistics.fmean(cached), 1) if cached else 0.0,
            "failure_reasons": dict(reasons),
        }

    # 同时计算真实时间序端到端 Arm B（命中 25 条用 slot_bind，冷启动 5 条用 full_plan）
    b_e2e_flags_30 = [
        by_arm["slot_bind"][rid]["ex_value_match"]
        if rid in set(hit25_ids)
        else by_arm["full_plan"][rid]["ex_value_match"]
        for rid in pa30_ids
    ]
    a_flags_30 = [by_arm["full_plan"][rid]["ex_value_match"] for rid in pa30_ids]
    b_pure_flags_30 = [by_arm["slot_bind"][rid]["ex_value_match"] for rid in pa30_ids]
    c_flags_30 = [by_arm["no_plan"][rid]["ex_value_match"] for rid in pa30_ids]

    a_flags_25 = [by_arm["full_plan"][rid]["ex_value_match"] for rid in hit25_ids]
    b_flags_25 = [by_arm["slot_bind"][rid]["ex_value_match"] for rid in hit25_ids]
    c_flags_25 = [by_arm["no_plan"][rid]["ex_value_match"] for rid in hit25_ids]

    b_flags_24 = [by_arm["slot_bind"][rid]["ex_value_match"] for rid in mismatch24_ids]
    d_flags_24 = [by_arm["unintercepted_mismatch"][rid]["ex_value_match"] for rid in mismatch24_ids]

    # 收集 A 与 B 分歧样本供人工审计
    divergences_b_vs_a = []
    for rid in pa30_ids:
        ra, rb = by_arm["full_plan"][rid], by_arm["slot_bind"][rid]
        if ra["ex_value_match"] != rb["ex_value_match"]:
            divergences_b_vs_a.append({
                "req_id": rid,
                "task_id": ra["task_id"],
                "query_pattern": ra["query_pattern"],
                "in_hit25": rid in set(hit25_ids),
                "full_plan_ex": ra["ex_value_match"],
                "slot_bind_ex": rb["ex_value_match"],
                "full_plan_reason": ra["ex_value_reason"],
                "slot_bind_reason": rb["ex_value_reason"],
            })

    summary = {
        "model_slot": args.model_slot,
        "served_model": model,
        "online_visible_only_prompt": True,
        "arms_all_30": {
            "A_full_plan": _arm_stats("full_plan", pa30_ids),
            "B_slot_bind_pure_30": _arm_stats("slot_bind", pa30_ids),
            "B_slot_bind_e2e_30_with_5_cold_fallback": {
                "n": len(pa30_ids),
                "ex_value_pass_cnt": sum(b_e2e_flags_30),
                "ex_value_acc_pct": round(100.0 * sum(b_e2e_flags_30) / len(pa30_ids), 2),
            },
            "C_no_plan": _arm_stats("no_plan", pa30_ids),
        },
        "arms_hit_subset_25": {
            "A_full_plan": _arm_stats("full_plan", hit25_ids),
            "B_slot_bind": _arm_stats("slot_bind", hit25_ids),
            "C_no_plan": _arm_stats("no_plan", hit25_ids),
        },
        "negative_control_mismatch_24": {
            "B_slot_bind_on_24": _arm_stats("slot_bind", mismatch24_ids),
            "D_unintercepted_mismatch_on_24": _arm_stats("unintercepted_mismatch", mismatch24_ids),
        },
        "paired_mcnemar_tests": {
            "B_pure_vs_A_all30": exact_mcnemar_test(b_pure_flags_30, a_flags_30),
            "B_e2e_vs_A_all30": exact_mcnemar_test(b_e2e_flags_30, a_flags_30),
            "B_vs_A_hit25": exact_mcnemar_test(b_flags_25, a_flags_25),
            "A_vs_C_all30": exact_mcnemar_test(a_flags_30, c_flags_30),
            "B_pure_vs_C_all30": exact_mcnemar_test(b_pure_flags_30, c_flags_30),
            "B_vs_C_hit25": exact_mcnemar_test(b_flags_25, c_flags_25),
            "B_vs_D_mismatch24": exact_mcnemar_test(b_flags_24, d_flags_24),
        },
        "divergences_B_vs_A": divergences_b_vs_a,
    }

    io.write_json(OUT_SUMMARY, summary)
    print(f"\n已完成全部 {len(jobs)} 项端到端验证，汇总已写 {OUT_SUMMARY}")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
