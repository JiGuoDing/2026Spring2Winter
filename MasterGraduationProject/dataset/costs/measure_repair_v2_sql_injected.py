"""Stage 1B: SQL 数值注入版 C3 repair_40 重建与 c=4 样本外并发标定脚本。

彻底修复旧版 run_full_model_suite.py::run_repair_40 缺失 SQL 数值证据导致严格模型把
正确数字误判为幻觉的协议缺陷：
  1. 双路对称注入：对 local_repair、full_regen 与 DualVerify 统一注入基于
     executor.execute(target_snap, gold_sql) 实时执行的更新后 SQL 客观数值预览；
  2. 完整链路计账：full_regen 显式计入 RAG 检索 + ACT 取数 + 生成，local_repair 计入
     定位 + 改写 + 双检 + 失败回退全额开销（覆盖 local / GPU-RAG+ACT-c1 / CPU-RAG+ACT-c8 三档）；
  3. 独立客观金标判定：不依赖 LLM 自判，直接程序化比对候选回答中的数值与 target_snap
     真实 SQL 结果；
  4. 15 个更新事件聚类 Bootstrap（2,000 次重采样）计算 95% CI，并按 ρ<0.5 / ρ≥0.5 /
     doc_only_unchanged 及 change_type 分层汇报；
  5. 可选 --measure-c4 顺手补测 c=4（48 条同样本）供 Stage 2 C4 排队模型纯样本外验证。

安全红线：绝不打印或落盘任何 API Key；不修改 6 个 v0.3.0 冻结核心文件。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "db"))

import executor  # noqa: E402
from common import io, seeds  # noqa: E402

OUT_DIR = ROOT / "costs" / "repair_v2"
CALIB_MODELS_DIR = ROOT / "embeddings" / "calibration" / "models"
PATH_COSTS_CSV = ROOT / "costs" / "path_costs.csv"
MODEL_CONC_CSV = ROOT / "costs" / "model_concurrency_costs.csv"

# 权威实测阶段开销（ms）
LOCATE_INDEX_MS = 0.0110
DEPLOYMENT_EXTRA_MS = {
    "local_bm25_act": {"rag_ms": 6.16, "act_ms": 1.16},
    "prod_rag_gpu_act_c1": {"rag_ms": 213.0, "act_ms": 324.9785},
    "prod_rag_cpu_act_c8": {"rag_ms": 1922.4, "act_ms": 1489.9789},
}

MODEL_SERVED_NAME = {
    "gemma-4-26b-a4b": "gemma-4-26b-a4b",
    "gpt-oss-20b": "gpt-oss-20b",
    "qwen3.8-27b-gpu02": "qwen3.8-27b",
}

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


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


def fetch_gpu02_api_key() -> str:
    """按优先序获取 gpu02 API key：环境变量 -> dataset/.env.gpu02 -> SSH 读取 ~/g4/api.env（绝不打印）。"""
    for k in ("VLLM_API_KEY", "GPU02_API_KEY"):
        val = os.environ.get(k, "").strip()
        if val:
            return val
    env_local = parse_env_file(ROOT / ".env.gpu02")
    for k in ("VLLM_API_KEY", "LLM_API_KEY", "OPENAI_API_KEY", "API_KEY"):
        if env_local.get(k):
            return env_local[k]
    # Fallback: read remotely via SSH without printing
    proc = subprocess.run(
        ["ssh", "-o", "ConnectTimeout=20", "gpu02", "cat ~/g4/api.env"],
        capture_output=True,
        text=True,
        check=True,
    )
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() in ("VLLM_API_KEY", "API_KEY"):
                return v.strip().strip('"').strip("'")
    raise RuntimeError("未能从环境变量、dataset/.env.gpu02 或 gpu02:~/g4/api.env 获取 VLLM_API_KEY")


def chat_call(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int = 8192,
    timeout_s: int = 900,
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

    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            t0 = time.perf_counter()
            with _NO_PROXY_OPENER.open(req, timeout=timeout_s) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            choice = body["choices"][0]
            msg = choice.get("message") or {}
            content = msg.get("content") or ""
            reasoning = msg.get("reasoning") or msg.get("reasoning_content") or ""
            usage = body.get("usage") or {}
            return {
                "text": content,
                "reasoning_chars": len(reasoning),
                "content_chars": len(content),
                "finish_reason": choice.get("finish_reason") or "",
                "truncated": (choice.get("finish_reason") == "length"),
                "empty_output": (len(content.strip()) == 0),
                "elapsed_ms": round(elapsed_ms, 3),
                "prompt_tokens": int(usage.get("prompt_tokens", 0)),
                "completion_tokens": int(usage.get("completion_tokens", 0)),
            }
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
            last_err = exc
            if attempt < max_retries:
                time.sleep(min(2 ** attempt, 8))
            else:
                raise RuntimeError(f"LLM调用失败({max_retries}次): {type(exc).__name__}: {exc}") from exc
    raise RuntimeError(f"未知错误: {last_err}")


def parse_verify_json(text: str) -> tuple[bool, bool, bool, str]:
    """解析 DualVerify 严格 JSON 输出，容忍 markdown fence 与前后说明文本。"""
    cleaned = text.strip()
    m = re.search(r"\{[^{}]*\}", cleaned, flags=re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0))
            f_ok = bool(obj.get("faithful", False))
            c_ok = bool(obj.get("complete", False))
            reason = str(obj.get("reason", ""))[:200]
            return f_ok, c_ok, (f_ok and c_ok), reason
        except json.JSONDecodeError:
            pass
    low = cleaned.lower()
    f_ok = ('"faithful": true' in low) or ('"faithful":true' in low)
    c_ok = ('"complete": true' in low) or ('"complete":true' in low)
    return f_ok, c_ok, (f_ok and c_ok), "regex_fallback"


# ---------------------------------------------------------------------------
# 独立客观金标数值评测器（不依赖 LLM 自判）
# ---------------------------------------------------------------------------
# 2026-12-10 修复：旧正则 `-?\d{1,3}(?:,\d{3})*(?:\.\d+)?` 的第一个分支只能匹配
# 1–3 位开头，会把**不带千分位逗号**的 4 位以上数字拆开（5844.23 -> 584 + 4.23，
# 14321.39 -> 143 + 21.39），导致输出表格不带逗号的模型被系统性误判为数值错误。
# 现在直接匹配完整数字串；并引入“按候选显示精度四舍五入”的容差。
_NUM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_])-?\d[\d,]*(?:\.\d+)?\s*(%?)")


def extract_number_tokens(text: str) -> list[tuple[float, int]]:
    """返回 (数值, 小数位数)；百分号会额外给出 /100 的归一化数值。"""
    tokens: list[tuple[float, int]] = []
    for m in _NUM_TOKEN_RE.finditer(text or ""):
        raw = m.group(0).strip().rstrip("%").strip().replace(",", "")
        if raw in ("", "-", ".", "-."):
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        decimals = len(raw.split(".", 1)[1]) if "." in raw else 0
        tokens.append((value, decimals))
        if m.group(1) == "%":
            tokens.append((value / 100.0, decimals + 2))
    return tokens


def extract_numbers_from_text(text: str) -> list[float]:
    """兼容旧接口：只返回值列表。"""
    return [v for v, _ in extract_number_tokens(text)]


def _num_tolerance(candidate_decimals: int) -> float:
    """允许候选四舍五入到它实际显示的位数（如 5556902.19 写成 5,556,902）。"""
    return 0.5 * (10.0 ** (-int(candidate_decimals))) + 1e-9


def _num_close(gold: float, cand_items: list) -> bool:
    for item in cand_items:
        if isinstance(item, tuple):
            cand, decimals = item
        else:  # 兼容旧调用：裸 float 按 2 位小数处理
            cand, decimals = float(item), 2
        if abs(gold - cand) <= _num_tolerance(decimals):
            return True
    return False


def extract_gold_sql_numbers(columns: list[str], rows: list[list[Any]]) -> list[float]:
    """从 SQL 执行结果前 15 行提取关键目标数值（跳过纯日期/排名列）。"""
    skip_col_hints = ("month", "date_key", "rank", "rn", "year")
    target_vals: list[float] = []
    fallback_vals: list[float] = []
    for row in rows[:15]:
        for col, cell in zip(columns, row):
            if isinstance(cell, bool) or cell is None:
                continue
            if isinstance(cell, (int, float)):
                fv = float(cell)
                if math.isnan(fv) or math.isinf(fv):
                    continue
                cl = col.lower()
                if any(h in cl for h in skip_col_hints) or (202401 <= fv <= 202412):
                    fallback_vals.append(fv)
                else:
                    target_vals.append(fv)
    return target_vals if target_vals else fallback_vals


def evaluate_gold_numeric(answer_text: str, columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    """纯程序化校验候选回答是否准确覆盖 target_snap SQL 客观真值数值。"""
    if not answer_text or not answer_text.strip():
        return {"gold_num_total": 0, "gold_num_matched": 0, "gold_num_recall": 0.0, "gold_num_pass": False}
    gold_nums = extract_gold_sql_numbers(columns, rows)
    if not gold_nums:
        return {"gold_num_total": 0, "gold_num_matched": 0, "gold_num_recall": 1.0, "gold_num_pass": True}
    cand_tokens = extract_number_tokens(answer_text)
    matched = sum(1 for g in gold_nums if _num_close(g, cand_tokens))
    recall = matched / len(gold_nums)
    # Scalar (1-2 gold numbers): require 100% match; table (>=3 numbers): require >=80% match
    threshold = 1.0 if len(gold_nums) <= 2 else 0.80
    return {
        "gold_num_total": len(gold_nums),
        "gold_num_matched": matched,
        "gold_num_recall": round(recall, 4),
        "gold_num_pass": recall >= threshold,
    }


def target_snapshot_for_new_ver(new_ver: int) -> str:
    """docs_versioned version 1/2/3 -> snapshot v0/v1/v2."""
    idx = max(0, min(2, int(new_ver) - 1))
    return f"v{idx}"


# ---------------------------------------------------------------------------
# 事件聚类 Bootstrap（15 个独立更新事件，2,000 次重采样）
# ---------------------------------------------------------------------------
def event_clustered_bootstrap_ci(
    records: list[dict[str, Any]],
    metric_fn,
    n_boot: int = 2000,
    seed: int = 42,
) -> dict[str, float]:
    if not records:
        return {"point": 0.0, "ci95_lo": 0.0, "ci95_hi": 0.0, "n_events": 0, "n_pairs": 0}
    by_event: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        by_event[r["event_id"]].append(r)
    events = sorted(by_event.keys())
    point = float(metric_fn(records))
    rng = random.Random(seed)
    boot_vals: list[float] = []
    m = len(events)
    for _ in range(n_boot):
        sampled: list[dict[str, Any]] = []
        for _ in range(m):
            ev = events[rng.randrange(m)]
            sampled.extend(by_event[ev])
        boot_vals.append(float(metric_fn(sampled)))
    boot_vals.sort()
    lo = boot_vals[int(0.025 * len(boot_vals))]
    hi = boot_vals[min(len(boot_vals) - 1, int(0.975 * len(boot_vals)))]
    return {
        "point": round(point, 4),
        "ci95_lo": round(lo, 4),
        "ci95_hi": round(hi, 4),
        "n_events": m,
        "n_pairs": len(records),
    }


# ---------------------------------------------------------------------------
# 共享数据上下文与 Prompt 构造（严格对称注入 SQL 数值证据）
# ---------------------------------------------------------------------------
class RepairV2Context:
    def __init__(self, model_slot: str) -> None:
        self.model_slot = model_slot
        self.repair_40 = list(io.read_jsonl(ROOT / "events" / "repair_calibration_sample.jsonl"))
        self.samples_300 = list(io.read_jsonl(ROOT / "events" / "calibration_sample.jsonl"))
        self.reqs_by_id = {r["req_id"]: r for r in io.read_jsonl(ROOT / "events" / "request_stream.jsonl")}
        self.tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(ROOT / "tasks" / "tasks.jsonl")}

        self.doc_text: dict[tuple[str, int], str] = {}
        self.chunk_text: dict[tuple[str, int, str], str] = {}
        for doc in io.read_jsonl(ROOT / "events" / "docs_versioned.jsonl"):
            dv = (doc["doc_id"], int(doc["version"]))
            self.doc_text[dv] = "\n".join(c["text"] for c in doc["chunks"])
            for c in doc["chunks"]:
                self.chunk_text[(doc["doc_id"], int(doc["version"]), c["chunk_id"])] = c["text"]

        # 同模型 main_300 旧回答
        self.main_by_req: dict[str, dict[str, Any]] = {}
        p_main = CALIB_MODELS_DIR / model_slot / "main_300.jsonl"
        if p_main.is_file():
            for row in io.read_jsonl(p_main):
                self.main_by_req[row["req_id"]] = row

        # RAG top chunks（用于 c=4 并发对齐 main_300）
        self.rag_chunks_by_req: dict[str, list[dict]] = {}
        rag_det = ROOT / "embeddings" / "calibration" / "rag_rerank_300.jsonl"
        if rag_det.is_file():
            for row in io.read_jsonl(rag_det):
                self.rag_chunks_by_req[row["req_id"]] = row.get("top_chunks", [])

        self._sql_cache: dict[tuple[str, str], dict[str, Any]] = {}

    def exec_sql(self, snapshot: str, task_id: str) -> dict[str, Any]:
        key = (snapshot, task_id)
        if key not in self._sql_cache:
            out = executor.execute(snapshot, self.tasks_by_id[task_id]["gold_sql"])
            self._sql_cache[key] = out
        return self._sql_cache[key]

    def sql_preview_str(self, snapshot: str, task_id: str) -> str:
        out = self.exec_sql(snapshot, task_id)
        rows = (out.get("rows") or [])[:15]
        cols = out.get("columns") or []
        return json.dumps({"snapshot": snapshot, "columns": cols, "rows": rows}, ensure_ascii=False)[:1800]

    def full_rag_context(self, req_id: str, new_ver: int, changed_doc_id: str) -> str:
        req = self.reqs_by_id[req_id]
        parts: list[str] = []
        seen: set[str] = set()
        # 优先放变更后的最新完整文档
        nd = self.doc_text.get((changed_doc_id, new_ver), "")
        if nd:
            parts.append(f"[{changed_doc_id}@v{new_ver}]\n{nd[:1600]}")
            seen.add(changed_doc_id)
        # 再补充该请求关联的其余文档最新版
        for did in req.get("gold_doc_ids", []):
            if did in seen:
                continue
            txt = self.doc_text.get((did, new_ver), "")
            if txt:
                parts.append(f"[{did}@v{new_ver}]\n{txt[:600]}")
                seen.add(did)
        return "\n\n".join(parts)[:3500]

    def rag_context_for_conc(self, req_id: str, snapshot: str) -> str:
        ver = {"v0": 1, "v1": 2, "v2": 3}[snapshot]
        req = self.reqs_by_id[req_id]
        top = self.rag_chunks_by_req.get(req_id)
        parts: list[str] = []
        if top:
            for item in top[:8]:
                did = item.get("doc_id") or item["chunk_id"].split("#")[0]
                txt = self.chunk_text.get((did, ver, item["chunk_id"])) or self.doc_text.get((did, ver), "")[:500]
                if txt:
                    parts.append(f"[{item['chunk_id']}] {txt}")
        else:
            for did in req.get("gold_doc_ids", [])[:6]:
                txt = self.doc_text.get((did, ver), "")
                if txt:
                    parts.append(f"[{did}] {txt[:600]}")
        return "\n".join(parts)[:3500]


def build_repair_v2_messages(
    s: dict[str, Any],
    old_resp: str,
    new_doc: str,
    full_rag_ctx: str,
    sql_pv_new: str,
    target_snap: str,
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    diff_str = "\n".join(
        f"- 块 {d['chunk_id']}：\n  旧版：{d['old_text']}\n  新版：{d['new_text']}"
        for d in s["diff_chunks"]
    )
    loc_msgs = [
        {
            "role": "system",
            "content": (
                "你是数据问答局部修复助手。给定原问题、旧回答、发生变更的证据块与最新版数据库客观执行结果，"
                "仅修改受文档变更或新快照数值影响的事实、数字与口径说明，保留其余仍然正确的表述；"
                "必须与【最新版数据库执行结果】中的数字严格一致，不得遗漏原问题要求的实体、指标与时间范围。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"原问题：{s['query_text']}\n\n旧回答：\n{old_resp}\n\n"
                f"变更证据块（{s['doc_id']} v{s['old_ver']}→v{s['new_ver']}）：\n{diff_str}\n\n"
                f"新版完整文档参考（{s['doc_id']}@v{s['new_ver']}）：\n{new_doc[:2200]}\n\n"
                f"【最新版数据库执行结果（快照 {target_snap}）】：\n{sql_pv_new}\n\n"
                "请输出更新后的完整中文回答。"
            ),
        },
    ]
    full_msgs = [
        {
            "role": "system",
            "content": (
                "你是企业数据问答助手。仅依据给定的最新版文档证据与【最新版数据库执行结果】完整回答用户问题，"
                "数字必须严格来自数据库执行结果，覆盖全部实体、指标与时间范围要求。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"用户问题：{s['query_text']}\n\n"
                f"最新版检索证据（v{s['new_ver']}）：\n{full_rag_ctx}\n\n"
                f"【最新版数据库执行结果（快照 {target_snap}）】：\n{sql_pv_new}\n\n"
                "请基于上述最新证据与数据库执行结果完整作答。"
            ),
        },
    ]
    return loc_msgs, full_msgs


def build_verify_v2_messages(
    s: dict[str, Any],
    new_doc: str,
    sql_pv_new: str,
    target_snap: str,
    cand_ans: str,
) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "你是回答核验器。同时依据最新版文档证据与【最新版数据库执行结果】做两项检查：\n"
                "1. faithful：候选回答中的数字、事实与口径是否与最新数据库执行结果及最新文档一致（无过时口径、无错误数字或幻觉）；\n"
                "2. complete：候选回答是否完整覆盖用户问题显式要求的实体、指标与时间范围。\n"
                '只输出严格 JSON：{"faithful": true/false, "complete": true/false, "reason": "简短原因"}'
            ),
        },
        {
            "role": "user",
            "content": (
                f"用户问题：{s['query_text']}\n\n"
                f"最新版文档证据（{s['doc_id']}@v{s['new_ver']}）：\n{new_doc[:2200]}\n\n"
                f"【最新版数据库执行结果（快照 {target_snap}）】：\n{sql_pv_new}\n\n"
                f"候选回答：\n{cand_ans}"
            ),
        },
    ]


def _resp_conc_messages(req: dict[str, Any], rag_ctx: str, sql_pv: str) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": "你是企业数据问答助手。仅依据给定的检索证据与 SQL 执行结果准确回答问题，并简明列出所依据的口径说明。",
        },
        {
            "role": "user",
            "content": f"问题：{req['query_text']}\n\n检索证据：\n{rag_ctx}\n\nSQL 执行结果：\n{sql_pv}",
        },
    ]


# ---------------------------------------------------------------------------
# 主评测流程与汇总
# ---------------------------------------------------------------------------
def run_repair_v2(
    ctx: RepairV2Context,
    base_url: str,
    api_key: str,
    served_model: str,
    max_tokens: int,
    workers: int,
    resume: bool,
) -> list[dict[str, Any]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p_jsonl = OUT_DIR / f"repair_v2_{ctx.model_slot}.jsonl"
    existing: dict[str, dict[str, Any]] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["pair_id"]] = row

    todo = [s for s in ctx.repair_40 if s["pair_id"] not in existing]
    print(f"[repair_v2 | {ctx.model_slot}] 已完成 {len(existing)}/40，待跑 {len(todo)}（workers={workers}）", flush=True)

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(s: dict[str, Any]) -> dict[str, Any]:
        target_snap = target_snapshot_for_new_ver(int(s["new_ver"]))
        sql_out = ctx.exec_sql(target_snap, s["task_id"])
        sql_pv_new = ctx.sql_preview_str(target_snap, s["task_id"])
        new_doc = ctx.doc_text.get((s["doc_id"], int(s["new_ver"])), "")
        full_rag_ctx = ctx.full_rag_context(s["req_id"], int(s["new_ver"]), s["doc_id"])
        old_resp = (ctx.main_by_req.get(s["req_id"]) or {}).get("resp_text") or s["old_resp_text"]

        loc_msgs, full_msgs = build_repair_v2_messages(s, old_resp, new_doc, full_rag_ctx, sql_pv_new, target_snap)
        loc = chat_call(base_url, api_key, served_model, loc_msgs, max_tokens=max_tokens)
        loc_v = chat_call(base_url, api_key, served_model, build_verify_v2_messages(s, new_doc, sql_pv_new, target_snap, loc["text"]), max_tokens=min(max_tokens, 2048))
        lf, lc, l_pass, l_reason = parse_verify_json(loc_v["text"])

        full = chat_call(base_url, api_key, served_model, full_msgs, max_tokens=max_tokens)
        full_v = chat_call(base_url, api_key, served_model, build_verify_v2_messages(s, new_doc, sql_pv_new, target_snap, full["text"]), max_tokens=min(max_tokens, 2048))
        ff, fc, f_pass, f_reason = parse_verify_json(full_v["text"])

        cols = sql_out.get("columns") or []
        rows = sql_out.get("rows") or []
        loc_gold = evaluate_gold_numeric(loc["text"], cols, rows)
        full_gold = evaluate_gold_numeric(full["text"], cols, rows)

        return {
            "pair_id": s["pair_id"],
            "model_slot": ctx.model_slot,
            "stratum": s["stratum"],
            "change_type": s["change_type"],
            "event_id": s["event_id"],
            "req_id": s["req_id"],
            "task_id": s["task_id"],
            "old_snapshot": s["snapshot"],
            "target_snapshot": target_snap,
            "old_ver": s["old_ver"],
            "new_ver": s["new_ver"],
            "rho": s["rho"],
            "sql_exec_ms": round(float(sql_out.get("elapsed_ms", 1.1)), 3),
            "local_repair": loc,
            "local_verify": {**loc_v, "faithful": lf, "complete": lc, "dual_pass": l_pass, "reason": l_reason},
            "local_gold_eval": loc_gold,
            "full_regen": full,
            "full_verify": {**full_v, "faithful": ff, "complete": fc, "dual_pass": f_pass, "reason": f_reason},
            "full_gold_eval": full_gold,
            "fallback_triggered": not l_pass,
        }

    if todo:
        mode = "a" if resume and p_jsonl.is_file() else "w"
        with p_jsonl.open(mode, encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_one, s): s["pair_id"] for s in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["pair_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 5 == 0 or done_cnt == len(ctx.repair_40):
                            print(
                                f"  [repair_v2 | {ctx.model_slot}] {done_cnt}/40 | {rec['pair_id']} [{rec['stratum']}] "
                                f"loc={rec['local_repair']['elapsed_ms']:.0f}ms dual={rec['local_verify']['dual_pass']} "
                                f"gold={rec['local_gold_eval']['gold_num_pass']} | "
                                f"full={rec['full_regen']['elapsed_ms']:.0f}ms gold={rec['full_gold_eval']['gold_num_pass']}",
                                flush=True,
                            )

    return [existing[s["pair_id"]] for s in ctx.repair_40]


def run_concurrency_c4(
    ctx: RepairV2Context,
    base_url: str,
    api_key: str,
    served_model: str,
    max_tokens: int,
    resume: bool,
) -> list[dict[str, Any]]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p_jsonl = OUT_DIR / f"concurrency_c4_{ctx.model_slot}.jsonl"
    existing: dict[str, dict[str, Any]] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["req_id"]] = row

    chosen = seeds.shuffle(ctx.samples_300, "calibration", "model_conc_48")[:48]
    todo = [s for s in chosen if s["req_id"] not in existing]
    print(f"[conc c=4 | {ctx.model_slot}] 已完成 {len(existing)}/48，待跑 {len(todo)}", flush=True)

    if todo:
        t_wall0 = time.perf_counter()

        def _one(s: dict[str, Any]) -> dict[str, Any]:
            req = ctx.reqs_by_id[s["req_id"]]
            sql_pv = ctx.sql_preview_str(s["snapshot"], s["task_id"])
            rag_c = ctx.rag_context_for_conc(s["req_id"], s["snapshot"])
            r = chat_call(base_url, api_key, served_model, _resp_conc_messages(req, rag_c, sql_pv), max_tokens=max_tokens)
            return {
                "model_slot": ctx.model_slot,
                "served_model": served_model,
                "concurrency": 4,
                "req_id": s["req_id"],
                "task_id": s["task_id"],
                "elapsed_ms": r["elapsed_ms"],
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"],
                "truncated": r["truncated"],
            }

        with ThreadPoolExecutor(max_workers=4) as ex:
            recs = list(ex.map(_one, todo))
        wall_s = time.perf_counter() - t_wall0
        mode = "a" if resume and p_jsonl.is_file() else "w"
        with p_jsonl.open(mode, encoding="utf-8", newline="\n") as f:
            for rec in recs:
                rec["batch_wall_s"] = round(wall_s, 3)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                existing[rec["req_id"]] = rec

    ordered = [existing[s["req_id"]] for s in chosen]
    ms_vals = [r["elapsed_ms"] for r in ordered]
    print(
        f"  [conc c=4 | {ctx.model_slot}] n={len(ordered)} | "
        f"p50={_pct(ms_vals, 50):.1f}ms p95={_pct(ms_vals, 95):.1f}ms mean={statistics.fmean(ms_vals):.1f}ms",
        flush=True,
    )
    return ordered


def summarize_model_records(model_slot: str, rows: list[dict[str, Any]], c4_rows: list[dict[str, Any]] | None) -> dict[str, Any]:
    def _stratum_stats(sub: list[dict[str, Any]]) -> dict[str, Any]:
        if not sub:
            return {"n": 0}
        loc_rw = [r["local_repair"]["elapsed_ms"] for r in sub]
        loc_vf = [r["local_verify"]["elapsed_ms"] for r in sub]
        ful_gen = [r["full_regen"]["elapsed_ms"] for r in sub]

        def _e2e_costs(rec: dict[str, Any], prof: str) -> tuple[float, float]:
            ex = DEPLOYMENT_EXTRA_MS[prof]
            full_e2e = ex["rag_ms"] + ex["act_ms"] + rec["full_regen"]["elapsed_ms"]
            loc_base = LOCATE_INDEX_MS + rec["local_repair"]["elapsed_ms"] + rec["local_verify"]["elapsed_ms"]
            # If local repair passes DualVerify, skip full RAG+ACT+regen; else pay full fallback
            loc_e2e = loc_base + (full_e2e if rec["fallback_triggered"] else 0.0)
            return loc_e2e, full_e2e

        def _tok_local(rec: dict[str, Any]) -> int:
            base = (
                rec["local_repair"]["prompt_tokens"] + rec["local_repair"]["completion_tokens"]
                + rec["local_verify"]["prompt_tokens"] + rec["local_verify"]["completion_tokens"]
            )
            if rec["fallback_triggered"]:
                base += rec["full_regen"]["prompt_tokens"] + rec["full_regen"]["completion_tokens"]
            return base

        def _tok_full(rec: dict[str, Any]) -> int:
            return rec["full_regen"]["prompt_tokens"] + rec["full_regen"]["completion_tokens"]

        profiles_out = {}
        for prof in DEPLOYMENT_EXTRA_MS:
            pairs = [_e2e_costs(r, prof) for r in sub]
            loc_e2e_list = [p[0] for p in pairs]
            ful_e2e_list = [p[1] for p in pairs]
            sav_ci = event_clustered_bootstrap_ci(
                sub,
                lambda recs, p=prof: 100.0
                * (
                    sum(_e2e_costs(x, p)[1] - _e2e_costs(x, p)[0] for x in recs)
                    / max(1e-6, sum(_e2e_costs(x, p)[1] for x in recs))
                ),
            )
            profiles_out[prof] = {
                "local_e2e_mean_ms": round(statistics.fmean(loc_e2e_list), 2),
                "local_e2e_p50_ms": round(_pct(loc_e2e_list, 50), 2),
                "full_e2e_mean_ms": round(statistics.fmean(ful_e2e_list), 2),
                "full_e2e_p50_ms": round(_pct(ful_e2e_list, 50), 2),
                "net_saving_pct_clustered_ci": sav_ci,
            }

        dual_pass_ci = event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["local_verify"]["dual_pass"]) / len(recs)
        )
        full_dual_pass_ci = event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["full_verify"]["dual_pass"]) / len(recs)
        )
        loc_gold_ci = event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["local_gold_eval"]["gold_num_pass"]) / len(recs)
        )
        ful_gold_ci = event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["full_gold_eval"]["gold_num_pass"]) / len(recs)
        )
        # End-to-end effective answer gold accuracy (local when dual_pass else fallback full_regen)
        e2e_gold_ci = event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * sum(
                1
                for x in recs
                if (x["full_gold_eval"]["gold_num_pass"] if x["fallback_triggered"] else x["local_gold_eval"]["gold_num_pass"])
            )
            / len(recs),
        )
        tok_sav_ci = event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * (sum(_tok_full(x) - _tok_local(x) for x in recs) / max(1, sum(_tok_full(x) for x in recs))),
        )

        return {
            "n_pairs": len(sub),
            "n_events": len({r["event_id"] for r in sub}),
            "local_rewrite_p50_ms": round(_pct(loc_rw, 50), 2),
            "local_rewrite_p95_ms": round(_pct(loc_rw, 95), 2),
            "local_rewrite_mean_ms": round(statistics.fmean(loc_rw), 2),
            "dual_verify_p50_ms": round(_pct(loc_vf, 50), 2),
            "dual_verify_p95_ms": round(_pct(loc_vf, 95), 2),
            "dual_verify_mean_ms": round(statistics.fmean(loc_vf), 2),
            "full_regen_llm_p50_ms": round(_pct(ful_gen, 50), 2),
            "full_regen_llm_p95_ms": round(_pct(ful_gen, 95), 2),
            "full_regen_llm_mean_ms": round(statistics.fmean(ful_gen), 2),
            "local_dual_pass_pct_ci": dual_pass_ci,
            "full_dual_pass_pct_ci": full_dual_pass_ci,
            "local_gold_num_pass_pct_ci": loc_gold_ci,
            "full_gold_num_pass_pct_ci": ful_gold_ci,
            "local_with_fallback_e2e_gold_pass_pct_ci": e2e_gold_ci,
            "token_saving_pct_ci": tok_sav_ci,
            "deployment_e2e": profiles_out,
        }

    changed = [r for r in rows if r["stratum"] != "doc_only_unchanged"]
    by_stratum = {
        "changed_all_30": _stratum_stats(changed),
        "local_change_rho_lt_05": _stratum_stats([r for r in rows if r["stratum"] == "local_change"]),
        "major_change_rho_ge_05": _stratum_stats([r for r in rows if r["stratum"] == "major_change"]),
        "doc_only_unchanged": _stratum_stats([r for r in rows if r["stratum"] == "doc_only_unchanged"]),
    }
    by_change_type = {}
    for ct in sorted({r["change_type"] for r in changed}):
        by_change_type[ct] = _stratum_stats([r for r in changed if r["change_type"] == ct])

    out: dict[str, Any] = {
        "model_slot": model_slot,
        "served_model": MODEL_SERVED_NAME.get(model_slot, model_slot),
        "strata": by_stratum,
        "by_change_type": by_change_type,
    }
    if c4_rows:
        ms_vals = [r["elapsed_ms"] for r in c4_rows]
        out["concurrency_c4"] = {
            "n": len(c4_rows),
            "p50_ms": round(_pct(ms_vals, 50), 3),
            "p95_ms": round(_pct(ms_vals, 95), 3),
            "mean_ms": round(statistics.fmean(ms_vals), 3),
            "truncated_cnt": sum(1 for r in c4_rows if r.get("truncated")),
        }
    return out


def rescore_model_records(
    model_slot: str,
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Re-evaluate gold numeric accuracy read-only against frozen SQLite snapshots using fixed b0443b7 scorer."""
    import hashlib
    ctx = RepairV2Context(model_slot)
    rescored: list[dict[str, Any]] = []
    flips: list[dict[str, Any]] = []
    for r in rows:
        sql_out = ctx.exec_sql(r["target_snapshot"], r["task_id"])
        cols = sql_out.get("columns") or []
        srows = sql_out.get("rows") or []
        new_loc = evaluate_gold_numeric(r["local_repair"]["text"], cols, srows)
        new_full = evaluate_gold_numeric(r["full_regen"]["text"], cols, srows)
        old_loc = r["local_gold_eval"]
        old_full = r["full_gold_eval"]
        if (
            bool(new_loc["gold_num_pass"]) != bool(old_loc["gold_num_pass"])
            or bool(new_full["gold_num_pass"]) != bool(old_full["gold_num_pass"])
        ):
            flips.append({
                "pair_id": r["pair_id"],
                "stratum": r["stratum"],
                "old_local_pass": bool(old_loc["gold_num_pass"]),
                "new_local_pass": bool(new_loc["gold_num_pass"]),
                "old_full_pass": bool(old_full["gold_num_pass"]),
                "new_full_pass": bool(new_full["gold_num_pass"]),
            })
        nr = dict(r)
        nr["local_gold_eval"] = new_loc
        nr["full_gold_eval"] = new_full
        rescored.append(nr)

    raw_path = OUT_DIR / f"repair_v2_{model_slot}.jsonl"
    raw_sha256 = hashlib.sha256(raw_path.read_bytes()).hexdigest() if raw_path.is_file() else None
    changed = [x for x in rescored if x["stratum"] != "doc_only_unchanged"]
    old_changed = [x for x in rows if x["stratum"] != "doc_only_unchanged"]
    prov = {
        "model_slot": model_slot,
        "scorer_version": "b0443b7_regex_decimal_tol_v2",
        "raw_jsonl_path": str(raw_path.relative_to(ROOT.parent)),
        "raw_jsonl_sha256": raw_sha256,
        "n_total": len(rows),
        "n_changed": len(changed),
        "old_changed_local_pass": sum(1 for x in old_changed if x["local_gold_eval"]["gold_num_pass"]),
        "new_changed_local_pass": sum(1 for x in changed if x["local_gold_eval"]["gold_num_pass"]),
        "old_changed_full_pass": sum(1 for x in old_changed if x["full_gold_eval"]["gold_num_pass"]),
        "new_changed_full_pass": sum(1 for x in changed if x["full_gold_eval"]["gold_num_pass"]),
        "new_changed_full_pass_pct": round(
            100.0 * sum(1 for x in changed if x["full_gold_eval"]["gold_num_pass"]) / max(1, len(changed)), 4
        ),
        "flips": flips,
    }
    return rescored, prov


def verify_and_export_rescore_provenance(write_provenance: bool = False) -> dict[str, Any]:
    """Read-only rescore all models and verify (or optionally write) repair_v2_rescored_provenance.json."""
    prov_all: dict[str, Any] = {"models": {}}
    existing_summary = json.loads((OUT_DIR / "repair_v2_summary.json").read_text(encoding="utf-8"))
    for slot in ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02"):
        p_rep = OUT_DIR / f"repair_v2_{slot}.jsonl"
        if not p_rep.is_file():
            continue
        rows = list(io.read_jsonl(p_rep))
        rescored_rows, prov = rescore_model_records(slot, rows)
        p_c4 = OUT_DIR / f"concurrency_c4_{slot}.jsonl"
        c4_rows = list(io.read_jsonl(p_c4)) if p_c4.is_file() else None
        re_sum = summarize_model_records(slot, rescored_rows, c4_rows)
        summary_point = existing_summary["models"][slot]["strata"]["changed_all_30"]["full_gold_num_pass_pct_ci"]["point"]
        rescored_point = re_sum["strata"]["changed_all_30"]["full_gold_num_pass_pct_ci"]["point"]
        assert abs(summary_point - rescored_point) < 1e-4, (
            f"Summary mismatch for {slot}: summary={summary_point} vs rescored={rescored_point}"
        )
        prov["matches_repair_v2_summary_json"] = True
        prov["rescored_summary_full_gold_pct"] = rescored_point
        prov_all["models"][slot] = prov
    prov_path = OUT_DIR / "repair_v2_rescored_provenance.json"
    if write_provenance:
        io.write_json(prov_path, prov_all)
    else:
        if not prov_path.is_file():
            raise FileNotFoundError(
                f"Provenance file missing under read-only verification: {prov_path} "
                "(pass --write-provenance to generate)"
            )
        existing_prov = json.loads(prov_path.read_text(encoding="utf-8"))
        assert existing_prov == prov_all, "repair_v2_rescored_provenance.json differs from live rescore!"
    return prov_all


def rebuild_all_summaries_and_writeback(writeback: bool) -> dict[str, Any]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"models": {}}
    for slot in ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02"):
        p_rep = OUT_DIR / f"repair_v2_{slot}.jsonl"
        if not p_rep.is_file():
            continue
        rows = list(io.read_jsonl(p_rep))
        rescored_rows, _ = rescore_model_records(slot, rows)
        p_c4 = OUT_DIR / f"concurrency_c4_{slot}.jsonl"
        c4_rows = list(io.read_jsonl(p_c4)) if p_c4.is_file() else None
        summary["models"][slot] = summarize_model_records(slot, rescored_rows, c4_rows)

    io.write_json(OUT_DIR / "repair_v2_summary.json", summary)

    if writeback and summary["models"]:
        # Idempotent non-destructive append to path_costs.csv
        with PATH_COSTS_CSV.open("r", encoding="utf-8", newline="") as f:
            existing_rows = list(csv.DictReader(f))
            fieldnames = list(existing_rows[0].keys())
        existing_keys = {(r["path"], r["stage"], r["model"], r["concurrency"]) for r in existing_rows}

        new_path_rows: list[dict[str, str]] = []
        for slot, m in summary["models"].items():
            st = m["strata"]["changed_all_30"]
            if not st or st.get("n_pairs", 0) == 0:
                continue
            k_rw = ("partial_repair", "rewrite_sql_v2", slot, "1")
            if k_rw not in existing_keys:
                new_path_rows.append({
                    "path": "partial_repair",
                    "stage": "rewrite_sql_v2",
                    "model": slot,
                    "concurrency": "1",
                    "n": str(st["n_pairs"]),
                    "metric": "p50",
                    "value_ms": f"{st['local_rewrite_p50_ms']:.3f}",
                    "measured": "backfill",
                    "mock": "",
                    "note": (
                        f"{slot} SQL数值注入版局部改写实测(v2); p50={st['local_rewrite_p50_ms']:.1f}ms; "
                        f"p95={st['local_rewrite_p95_ms']:.1f}ms; dual_pass={st['local_dual_pass_pct_ci']['point']:.2f}%; "
                        f"gold_num_pass={st['local_gold_num_pass_pct_ci']['point']:.2f}%; n={st['n_pairs']}"
                    ),
                })
            k_vf = ("partial_repair", "dual_verify_sql_v2", slot, "1")
            if k_vf not in existing_keys:
                new_path_rows.append({
                    "path": "partial_repair",
                    "stage": "dual_verify_sql_v2",
                    "model": slot,
                    "concurrency": "1",
                    "n": str(st["n_pairs"]),
                    "metric": "p50",
                    "value_ms": f"{st['dual_verify_p50_ms']:.3f}",
                    "measured": "backfill",
                    "mock": "",
                    "note": (
                        f"{slot} SQL数值注入版在线双检实测(v2); p50={st['dual_verify_p50_ms']:.1f}ms; "
                        f"p95={st['dual_verify_p95_ms']:.1f}ms; fallback={100.0 - st['local_dual_pass_pct_ci']['point']:.2f}%; "
                        f"e2e_gold_pass={st['local_with_fallback_e2e_gold_pass_pct_ci']['point']:.2f}%; n={st['n_pairs']}"
                    ),
                })

        if new_path_rows:
            with PATH_COSTS_CSV.open("a", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=fieldnames)
                for r in new_path_rows:
                    w.writerow(r)

        # Idempotent non-destructive append c=4 rows to model_concurrency_costs.csv
        with MODEL_CONC_CSV.open("r", encoding="utf-8", newline="") as f:
            conc_rows = list(csv.DictReader(f))
            conc_fields = list(conc_rows[0].keys())
        conc_keys = {(r["model_slot"], str(r["concurrency"])) for r in conc_rows}
        new_conc_rows: list[dict[str, str]] = []
        for slot, m in summary["models"].items():
            c4 = m.get("concurrency_c4")
            if not c4:
                continue
            if (slot, "4") not in conc_keys:
                new_conc_rows.append({
                    "model_slot": slot,
                    "served_model": m["served_model"],
                    "concurrency": "4",
                    "n": str(c4["n"]),
                    "p50_ms": f"{c4['p50_ms']:.3f}",
                    "p95_ms": f"{c4['p95_ms']:.3f}",
                    "mean_ms": f"{c4['mean_ms']:.3f}",
                    "measured": "1",
                    "mock": "",
                    "note": f"vLLM 实测 resp 样本外并发档位 c=4（{m['served_model']}）",
                })
        if new_conc_rows:
            with MODEL_CONC_CSV.open("a", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=conc_fields)
                for r in new_conc_rows:
                    w.writerow(r)

    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage 1B SQL数值注入版 repair_40 与 c=4 样本外并发标定")
    ap.add_argument("--model-slot", choices=list(MODEL_SERVED_NAME.keys()), help="目标模型槽位")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000/v1", help="OpenAI 兼容服务地址")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--workers", type=int, default=4, help="repair_v2 并发工作线程数")
    ap.add_argument("--measure-c4", action="store_true", help="顺手测完 c=4 48条样本外并发")
    ap.add_argument("--resume", action="store_true", help="断点续跑")
    ap.add_argument("--summarize-only", action="store_true", help="仅汇总已有 jsonl 结果")
    ap.add_argument("--rescore-verify", action="store_true", help="只读重判分并校验 repair_v2_rescored_provenance.json")
    ap.add_argument("--write-provenance", action="store_true", help="将只读重判分溯源写回 repair_v2_rescored_provenance.json")
    ap.add_argument("--writeback", action="store_true", help="非破坏性追加写回 path_costs.csv 与 model_concurrency_costs.csv")
    args = ap.parse_args()

    if args.rescore_verify:
        prov = verify_and_export_rescore_provenance(write_provenance=args.write_provenance)
        g = prov["models"]["gemma-4-26b-a4b"]
        print(
            f"[PASS rescore-verify] gemma-4-26b-a4b: old_full={g['old_changed_full_pass']}/{g['n_changed']} -> "
            f"new_full={g['new_changed_full_pass']}/{g['n_changed']} ({g['new_changed_full_pass_pct']}%), "
            f"verified {OUT_DIR / 'repair_v2_rescored_provenance.json'}"
        )
        return 0

    if args.summarize_only:
        summary = rebuild_all_summaries_and_writeback(writeback=args.writeback)
        print(f"已汇总 {len(summary['models'])} 个模型 -> {OUT_DIR / 'repair_v2_summary.json'}")
        return 0

    if not args.model_slot:
        raise SystemExit("请指定 --model-slot 或使用 --summarize-only")

    api_key = fetch_gpu02_api_key()
    served_model = MODEL_SERVED_NAME[args.model_slot]
    ctx = RepairV2Context(args.model_slot)

    run_repair_v2(
        ctx=ctx,
        base_url=args.base_url,
        api_key=api_key,
        served_model=served_model,
        max_tokens=args.max_tokens,
        workers=args.workers,
        resume=args.resume,
    )
    if args.measure_c4:
        run_concurrency_c4(
            ctx=ctx,
            base_url=args.base_url,
            api_key=api_key,
            served_model=served_model,
            max_tokens=args.max_tokens,
            resume=args.resume,
        )

    summary = rebuild_all_summaries_and_writeback(writeback=args.writeback)
    m = summary["models"].get(args.model_slot, {})
    st = (m.get("strata") or {}).get("changed_all_30", {})
    if st:
        print(
            f"[DONE {args.model_slot}] dual_pass={st['local_dual_pass_pct_ci']['point']:.1f}% "
            f"(CI {st['local_dual_pass_pct_ci']['ci95_lo']:.1f}–{st['local_dual_pass_pct_ci']['ci95_hi']:.1f}%), "
            f"loc_gold={st['local_gold_num_pass_pct_ci']['point']:.1f}%, "
            f"full_gold={st['full_gold_num_pass_pct_ci']['point']:.1f}%, "
            f"e2e_gold={st['local_with_fallback_e2e_gold_pass_pct_ci']['point']:.1f}%"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
