"""多模型统一全量标定套件（v0.7.0，支持 gemma-4-26b-a4b / Qwen3.8-27B 等任意 OpenAI 兼容服务）。

按模型槽位隔离存放在 dataset/embeddings/calibration/models/<model_slot>/，永不覆盖 v0.3.0 冻结数据：
  - probe_3.json              : 3 条烟雾探测（耗时/思考长度/截断核验）
  - main_300.jsonl / .csv     : 300 条主流程（plan + resp，注入真实 SQL 结果 + 现代 RAG 证据）
  - branch_120.jsonl          : 120 对分支配对（full: plan+full_ctx vs cache: short_ctx）
  - repair_40.jsonl           : 40 对 C3 局部修复 + 在线双检 + 完整重生成 + 完整双检
  - plan_adapt_30.jsonl       : 30 条计划模板适配（PlanAdapt）vs 从头规划（FullPlan）
  - concurrency_c1_8_16.jsonl : 48 条 × c=1/8/16 模型并发尾延迟与吞吐
  - suite_summary.json        : 完整分位数、token、通过率与元数据汇总

安全红线：凭据仅从 dataset/.env 或环境变量读取，绝不打印、绝不写入任何产物。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "db"))

import executor  # noqa: E402
from common import io, seeds  # noqa: E402

CALIB_MODELS_DIR = ROOT / "embeddings" / "calibration" / "models"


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


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, int(round((p / 100.0) * (len(s) - 1)))))
    return s[idx]


def chat_call(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    max_tokens: int = 8192,
    timeout_s: int = 600,
    max_retries: int = 3,
) -> dict:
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
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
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
                raise RuntimeError(f"调用失败({max_retries}次): {type(exc).__name__}: {exc}") from exc
    raise RuntimeError(f"未知错误: {last_err}")


class SharedContext:
    """只读加载数据集基础表，避免各 suite 重复读盘。"""

    def __init__(self) -> None:
        self.samples_300 = list(io.read_jsonl(ROOT / "events" / "calibration_sample.jsonl"))
        self.reqs_by_id = {r["req_id"]: r for r in io.read_jsonl(ROOT / "events" / "request_stream.jsonl")}
        self.tasks_by_id = {t["task_id"]: t for t in io.read_jsonl(ROOT / "tasks" / "tasks.jsonl")}
        self.ctx_by_req = {c["req_id"]: c for c in io.read_jsonl(ROOT / "events" / "request_context.jsonl")}
        self.branch_120 = list(io.read_jsonl(ROOT / "labels" / "branch_pairs.jsonl"))
        self.repair_40 = list(io.read_jsonl(ROOT / "events" / "repair_calibration_sample.jsonl"))

        # 块文本索引（支持现代 RAG 上下文拼装）
        self.chunk_text: dict[tuple[str, int, str], str] = {}
        self.doc_text: dict[tuple[str, int], str] = {}
        for doc in io.read_jsonl(ROOT / "events" / "docs_versioned.jsonl"):
            dv = (doc["doc_id"], int(doc["version"]))
            parts = []
            for ch in doc["chunks"]:
                self.chunk_text[(doc["doc_id"], int(doc["version"]), ch["chunk_id"])] = ch["text"]
                parts.append(ch["text"])
            self.doc_text[dv] = "\n".join(parts)

        # 读取现代 RAG 300 条实测命中块（若有）
        rag_det = ROOT / "embeddings" / "calibration" / "rag_rerank_300.jsonl"
        self.rag_chunks_by_req: dict[str, list[dict]] = {}
        if rag_det.is_file():
            for row in io.read_jsonl(rag_det):
                self.rag_chunks_by_req[row["req_id"]] = row.get("top_chunks", [])

        # 读取本地实测 act 耗时（模板）与现代 RAG 耗时
        self.tpl_act_ms: dict[str, float] = {}
        with (ROOT / "events" / "real_calibration_300.template.csv").open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                self.tpl_act_ms[r["req_id"]] = float(r["t_act_ms"]) if r.get("t_act_ms") else 1.1

        self._sql_cache: dict[tuple[str, str], str] = {}

    def exec_sql_preview(self, snapshot: str, task_id: str) -> str:
        key = (snapshot, task_id)
        if key not in self._sql_cache:
            out = executor.execute(snapshot, self.tasks_by_id[task_id]["gold_sql"])
            rows = (out.get("rows") or [])[:15]
            cols = out.get("columns") or []
            self._sql_cache[key] = json.dumps({"columns": cols, "rows": rows}, ensure_ascii=False)[:1500]
        return self._sql_cache[key]

    def rag_context(self, req_id: str, snapshot: str, max_chars: int = 3500) -> str:
        ver = {"v0": 1, "v1": 2, "v2": 3}.get(snapshot, 1)
        chunks = self.rag_chunks_by_req.get(req_id)
        parts: list[str] = []
        if chunks:
            for c in chunks:
                txt = self.chunk_text.get((c["doc_id"], int(c["version"]), c["chunk_id"]), "")
                if txt:
                    parts.append(f"[{c['doc_id']}@v{c['version']}] {txt}")
        else:
            req = self.reqs_by_id[req_id]
            for did in req["gold_doc_ids"][:4]:
                txt = self.doc_text.get((did, ver), "")
                if txt:
                    parts.append(f"[{did}@v{ver}] {txt[:700]}")
        return "\n".join(parts)[:max_chars]


def _plan_messages(req: dict) -> list[dict]:
    return [
        {
            "role": "system",
            "content": "你是企业智能取数规划助手。根据用户问题，简明列出 3–5 步中文执行计划（含检索、取数、校验与作答步骤）。",
        },
        {
            "role": "user",
            "content": f"问题：{req['query_text']}\n涉及阶段：{req['obj_types']}，计划模板参考：{req.get('plan_id')}，工具标识：{req.get('act_key')}",
        },
    ]


def _resp_messages(req: dict, rag_ctx: str, sql_preview: str, short_ctx: bool = False) -> list[dict]:
    if short_ctx:
        return [
            {"role": "system", "content": "你是企业数据问答助手。请直接基于给定取数结果简明作答，注明关键统计口径。"},
            {"role": "user", "content": f"问题：{req['query_text']}\n取数执行结果：{sql_preview}"},
        ]
    return [
        {
            "role": "system",
            "content": "你是企业数据问答助手。仅依据给定的检索证据与 SQL 执行结果准确回答问题，并简明列出所依据的口径说明。",
        },
        {
            "role": "user",
            "content": f"问题：{req['query_text']}\n\n检索证据：\n{rag_ctx}\n\nSQL 执行结果：\n{sql_preview}",
        },
    ]


def _parse_verify_json(text: str) -> tuple[bool, bool, bool]:
    try:
        s = text.strip()
        a, b = s.find("{"), s.rfind("}")
        obj = json.loads(s[a : b + 1]) if a != -1 and b != -1 else json.loads(s)
        f_ok = bool(obj.get("faithful", False))
        c_ok = bool(obj.get("complete", False))
        return f_ok, c_ok, (f_ok and c_ok)
    except Exception:  # noqa: BLE001
        return False, False, False


# ---------------------------------------------------------------- Suites
def run_probe(ctx: SharedContext, out_dir: Path, base_url: str, api_key: str, model: str, max_tokens: int) -> dict:
    print("[Suite 0: probe] 运行 3 条烟雾探测 ...", flush=True)
    recs = []
    for s in ctx.samples_300[:3]:
        req = ctx.reqs_by_id[s["req_id"]]
        sql_pv = ctx.exec_sql_preview(s["snapshot"], s["task_id"])
        rag_c = ctx.rag_context(s["req_id"], s["snapshot"])
        p = chat_call(base_url, api_key, model, _plan_messages(req), max_tokens=max_tokens)
        r = chat_call(base_url, api_key, model, _resp_messages(req, rag_c, sql_pv), max_tokens=max_tokens)
        rec = {
            "req_id": s["req_id"],
            "plan_ms": p["elapsed_ms"],
            "resp_ms": r["elapsed_ms"],
            "total_ms": round(p["elapsed_ms"] + r["elapsed_ms"], 2),
            "plan_reasoning_chars": p["reasoning_chars"],
            "resp_reasoning_chars": r["reasoning_chars"],
            "plan_tokens": p["completion_tokens"],
            "resp_tokens": r["completion_tokens"],
            "truncated": p["truncated"] or r["truncated"],
            "empty": p["empty_output"] or r["empty_output"],
            "resp_preview": r["text"][:120],
        }
        recs.append(rec)
        print(
            f"  {rec['req_id']}: plan={rec['plan_ms']:.0f}ms resp={rec['resp_ms']:.0f}ms "
            f"total={rec['total_ms']:.0f}ms | reasoning={rec['resp_reasoning_chars']}ch "
            f"| trunc={rec['truncated']} empty={rec['empty']}",
            flush=True,
        )
    out = {"model": model, "max_tokens": max_tokens, "samples": recs}
    io.write_json(out_dir / "probe_3.json", out)
    return out


def run_main_300(
    ctx: SharedContext, out_dir: Path, base_url: str, api_key: str, model: str,
    max_tokens: int, workers: int, resume: bool,
) -> list[dict]:
    p_jsonl = out_dir / "main_300.jsonl"
    existing: dict[str, dict] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["req_id"]] = row

    todo = [s for s in ctx.samples_300 if s["req_id"] not in existing]
    print(f"[Suite 1: main_300] 已完成 {len(existing)}/300，待跑 {len(todo)}（workers={workers}）", flush=True)

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(s: dict) -> dict:
        req = ctx.reqs_by_id[s["req_id"]]
        sql_pv = ctx.exec_sql_preview(s["snapshot"], s["task_id"])
        rag_c = ctx.rag_context(s["req_id"], s["snapshot"])
        t0 = time.perf_counter()
        p = chat_call(base_url, api_key, model, _plan_messages(req), max_tokens=max_tokens)
        r = chat_call(base_url, api_key, model, _resp_messages(req, rag_c, sql_pv), max_tokens=max_tokens)
        t_tot = (time.perf_counter() - t0) * 1000.0
        tok = p["prompt_tokens"] + p["completion_tokens"] + r["prompt_tokens"] + r["completion_tokens"]
        return {
            "req_id": s["req_id"],
            "task_id": s["task_id"],
            "snapshot": s["snapshot"],
            "t_plan_ms": p["elapsed_ms"],
            "t_resp_ms": r["elapsed_ms"],
            "t_act_ms": ctx.tpl_act_ms.get(s["req_id"], 1.1),
            "t_model_total_ms": round(p["elapsed_ms"] + r["elapsed_ms"], 3),
            "t_wall_ms": round(t_tot, 3),
            "token_cost": tok,
            "plan": {k: p[k] for k in ("prompt_tokens", "completion_tokens", "reasoning_chars", "content_chars", "finish_reason", "truncated", "empty_output")},
            "resp": {k: r[k] for k in ("prompt_tokens", "completion_tokens", "reasoning_chars", "content_chars", "finish_reason", "truncated", "empty_output")},
            "plan_text": p["text"],
            "resp_text": r["text"],
        }

    if todo:
        with p_jsonl.open("a", encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_one, s): s["req_id"] for s in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["req_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 30 == 0 or done_cnt == len(ctx.samples_300):
                            print(
                                f"  [main_300] {done_cnt}/300 | last={rec['req_id']} "
                                f"plan={rec['t_plan_ms']:.0f}ms resp={rec['t_resp_ms']:.0f}ms",
                                flush=True,
                            )

    ordered = [existing[s["req_id"]] for s in ctx.samples_300]
    # 导出标准 CSV
    cols = ["req_id", "task_id", "snapshot", "t_plan_ms", "t_resp_ms", "t_model_total_ms", "token_cost"]
    with (out_dir / "main_300.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in ordered:
            w.writerow({c: r[c] for c in cols})
    return ordered


def run_branch_120(
    ctx: SharedContext, out_dir: Path, base_url: str, api_key: str, model: str,
    max_tokens: int, workers: int, resume: bool,
) -> list[dict]:
    p_jsonl = out_dir / "branch_120.jsonl"
    existing: dict[str, dict] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["pair_id"]] = row

    todo = [b for b in ctx.branch_120 if b["pair_id"] not in existing]
    print(f"[Suite 2: branch_120] 已完成 {len(existing)}/120，待跑 {len(todo)}（workers={workers}）", flush=True)

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(b: dict) -> dict:
        req = ctx.reqs_by_id[b["req_id"]]
        snap = req["snapshot"]["index"]
        tid = b["task_id"]
        sql_pv = ctx.exec_sql_preview(snap, tid)
        rag_c = ctx.rag_context(b["req_id"], snap)

        p = chat_call(base_url, api_key, model, _plan_messages(req), max_tokens=max_tokens)
        r_full = chat_call(base_url, api_key, model, _resp_messages(req, rag_c, sql_pv, short_ctx=False), max_tokens=max_tokens)
        r_cache = chat_call(base_url, api_key, model, _resp_messages(req, "", sql_pv, short_ctx=True), max_tokens=max_tokens)

        t_full = round(p["elapsed_ms"] + r_full["elapsed_ms"], 3)
        t_cache = round(r_cache["elapsed_ms"], 3)
        g_local = float(b.get("g_local_ms") or 0.0)
        return {
            "pair_id": b["pair_id"],
            "req_id": b["req_id"],
            "task_id": tid,
            "t_model_full_ms": t_full,
            "t_model_cache_ms": t_cache,
            "g_local_ms": g_local,
            "g_e2e_ms": round(g_local + (t_full - t_cache), 3),
            "full_tokens": p["prompt_tokens"] + p["completion_tokens"] + r_full["prompt_tokens"] + r_full["completion_tokens"],
            "cache_tokens": r_cache["prompt_tokens"] + r_cache["completion_tokens"],
            "truncated": p["truncated"] or r_full["truncated"] or r_cache["truncated"],
        }

    if todo:
        with p_jsonl.open("a", encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_one, b): b["pair_id"] for b in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["pair_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 30 == 0 or done_cnt == len(ctx.branch_120):
                            print(f"  [branch_120] {done_cnt}/120 | full={rec['t_model_full_ms']:.0f}ms cache={rec['t_model_cache_ms']:.0f}ms", flush=True)

    return [existing[b["pair_id"]] for b in ctx.branch_120]


def run_repair_40(
    ctx: SharedContext, out_dir: Path, main_by_req: dict[str, dict],
    base_url: str, api_key: str, model: str, max_tokens: int, workers: int, resume: bool,
) -> list[dict]:
    p_jsonl = out_dir / "repair_40.jsonl"
    existing: dict[str, dict] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["pair_id"]] = row

    todo = [r for r in ctx.repair_40 if r["pair_id"] not in existing]
    print(f"[Suite 3: repair_40] 已完成 {len(existing)}/40，待跑 {len(todo)}（workers={workers}）", flush=True)

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(s: dict) -> dict:
        new_doc = ctx.doc_text[(s["doc_id"], int(s["new_ver"]))]
        # 优先使用本模型在 Suite 1 生成的同源旧回答，确保同模型自洽
        old_resp = (main_by_req.get(s["req_id"]) or {}).get("resp_text") or s["old_resp_text"]
        diff_str = "\n".join(
            f"- 块 {d['chunk_id']}：\n  旧版：{d['old_text']}\n  新版：{d['new_text']}"
            for d in s["diff_chunks"]
        )
        loc_msgs = [
            {
                "role": "system",
                "content": (
                    "你是数据问答局部修复助手。给定原问题、旧回答和发生变更的证据块，"
                    "仅修改受证据变更影响的事实与口径说明，保留其余仍然正确的表述；"
                    "不得遗漏原问题要求回答的任何实体、指标或时间范围。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"原问题：{s['query_text']}\n\n旧回答：\n{old_resp}\n\n"
                    f"变更证据块（{s['doc_id']} v{s['old_ver']}→v{s['new_ver']}）：\n{diff_str}\n\n"
                    f"新版完整文档参考：\n{new_doc[:3000]}\n\n请输出更新后的完整中文回答。"
                ),
            },
        ]
        full_msgs = [
            {"role": "system", "content": "你是企业数据问答助手。仅依据给定最新版本证据回答用户问题，覆盖全部实体、指标与时间范围要求。"},
            {"role": "user", "content": f"用户问题：{s['query_text']}\n\n最新证据（{s['doc_id']} v{s['new_ver']}）：\n{new_doc[:3500]}\n\n请基于最新证据完整作答。"},
        ]

        def verify_msgs(cand_ans: str) -> list[dict]:
            return [
                {
                    "role": "system",
                    "content": (
                        "你是回答核验器。仅根据用户问题和最新证据做两项检查：\n"
                        "1. faithful：候选回答中的事实和口径是否与最新证据一致（无过时口径或幻觉）；\n"
                        "2. complete：候选回答是否完整覆盖用户问题显式要求的实体、指标与时间范围（不得删去难修部分）。\n"
                        '只输出严格 JSON：{"faithful": true/false, "complete": true/false, "reason": "简短原因"}'
                    ),
                },
                {
                    "role": "user",
                    "content": f"用户问题：{s['query_text']}\n\n最新证据：\n{new_doc[:3000]}\n\n候选回答：\n{cand_ans}",
                },
            ]

        loc = chat_call(base_url, api_key, model, loc_msgs, max_tokens=max_tokens)
        loc_v = chat_call(base_url, api_key, model, verify_msgs(loc["text"]), max_tokens=min(max_tokens, 2048))
        lf, lc, l_pass = _parse_verify_json(loc_v["text"])

        full = chat_call(base_url, api_key, model, full_msgs, max_tokens=max_tokens)
        full_v = chat_call(base_url, api_key, model, verify_msgs(full["text"]), max_tokens=min(max_tokens, 2048))
        ff, fc, f_pass = _parse_verify_json(full_v["text"])

        return {
            "pair_id": s["pair_id"],
            "stratum": s["stratum"],
            "event_id": s["event_id"],
            "req_id": s["req_id"],
            "rho": s["rho"],
            "local_repair": loc,
            "local_verify": {**loc_v, "faithful": lf, "complete": lc, "dual_pass": l_pass},
            "full_regen": full,
            "full_verify": {**full_v, "faithful": ff, "complete": fc, "dual_pass": f_pass},
            "fallback_triggered": not l_pass,
        }

    if todo:
        with p_jsonl.open("a", encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_one, s): s["pair_id"] for s in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["pair_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 10 == 0 or done_cnt == len(ctx.repair_40):
                            print(
                                f"  [repair_40] {done_cnt}/40 | {rec['pair_id']} [{rec['stratum']}] "
                                f"loc={rec['local_repair']['elapsed_ms']:.0f}ms pass={rec['local_verify']['dual_pass']} "
                                f"full={rec['full_regen']['elapsed_ms']:.0f}ms",
                                flush=True,
                            )

    return [existing[s["pair_id"]] for s in ctx.repair_40]


def run_plan_adapt_30(
    ctx: SharedContext, out_dir: Path, main_by_req: dict[str, dict],
    base_url: str, api_key: str, model: str, max_tokens: int, workers: int, resume: bool,
) -> list[dict]:
    p_jsonl = out_dir / "plan_adapt_30.jsonl"
    existing: dict[str, dict] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["req_id"]] = row

    # 从 300 条中确定性抽取 30 条含 plan 的请求，配对同域/其他请求的 plan_text 作模板
    plan_reqs = [s for s in ctx.samples_300 if "plan" in ctx.reqs_by_id[s["req_id"]]["obj_types"]]
    chosen = seeds.shuffle(plan_reqs, "calibration", "plan_adapt_30")[:30]
    todo = [s for s in chosen if s["req_id"] not in existing]
    print(f"[Suite 4: plan_adapt_30] 已完成 {len(existing)}/30，待跑 {len(todo)}（workers={workers}）", flush=True)

    # 准备一个按域索引的历史计划模板池
    by_domain: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for s in plan_reqs:
        dom = ctx.reqs_by_id[s["req_id"]]["domain"]
        ptxt = (main_by_req.get(s["req_id"]) or {}).get("plan_text", "")
        if ptxt:
            by_domain[dom].append((s["req_id"], ptxt))

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(s: dict) -> dict:
        req = ctx.reqs_by_id[s["req_id"]]
        dom = req["domain"]
        tpl_id, tpl_txt = "generic", "1. 检索指标与字段口径；2. 关联维表并按时间过滤；3. 聚合排序；4. 校验并输出。"
        for rid, txt in by_domain.get(dom, []):
            if rid != s["req_id"]:
                tpl_id, tpl_txt = rid, txt
                break

        adapt_msgs = [
            {
                "role": "system",
                "content": (
                    "你是任务计划模板适配助手。给定一条历史同域执行计划模板和当前新问题，"
                    "判断该模板是否可直接绑定参数复用。若可适配，只输出修改后的精简步骤；"
                    "若任务结构不兼容，输出 JSON {\"compatible\": false, \"reason\": \"...\"}。"
                ),
            },
            {
                "role": "user",
                "content": f"历史计划模板（来自 {tpl_id}）：\n{tpl_txt[:1000]}\n\n当前新问题：{req['query_text']}\n请完成模板适配检查与参数绑定。",
            },
        ]
        full_p = chat_call(base_url, api_key, model, _plan_messages(req), max_tokens=max_tokens)
        adapt_p = chat_call(base_url, api_key, model, adapt_msgs, max_tokens=min(max_tokens, 2048))
        incompatible = ('"compatible": false' in adapt_p["text"].lower()) or adapt_p["empty_output"]
        return {
            "req_id": s["req_id"],
            "task_id": s["task_id"],
            "template_src_req_id": tpl_id,
            "full_plan_ms": full_p["elapsed_ms"],
            "adapt_plan_ms": adapt_p["elapsed_ms"],
            "full_plan_tokens": full_p["prompt_tokens"] + full_p["completion_tokens"],
            "adapt_plan_tokens": adapt_p["prompt_tokens"] + adapt_p["completion_tokens"],
            "adapt_failed_rework": incompatible,
            "fallback_extra_ms": adapt_p["elapsed_ms"],
            "truncated": full_p["truncated"] or adapt_p["truncated"],
        }

    if todo:
        with p_jsonl.open("a", encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(_one, s): s["req_id"] for s in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["req_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 10 == 0 or done_cnt == len(chosen):
                            print(f"  [plan_adapt_30] {done_cnt}/30 | full={rec['full_plan_ms']:.0f}ms adapt={rec['adapt_plan_ms']:.0f}ms", flush=True)

    return [existing[s["req_id"]] for s in chosen]


def run_concurrency_c1_8_16(
    ctx: SharedContext, out_dir: Path, base_url: str, api_key: str, model: str,
    max_tokens: int, resume: bool,
) -> list[dict]:
    p_jsonl = out_dir / "concurrency_c1_8_16.jsonl"
    existing: dict[tuple[int, str], dict] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[(int(row["concurrency"]), row["req_id"])] = row

    chosen = seeds.shuffle(ctx.samples_300, "calibration", "model_conc_48")[:48]
    print(f"[Suite 5: concurrency c=1/8/16] 样本 48 条 × 3 档，已完成 {len(existing)}/144", flush=True)

    for conc in (1, 8, 16):
        todo = [s for s in chosen if (conc, s["req_id"]) not in existing]
        if not todo:
            continue
        t_wall0 = time.perf_counter()

        def _one(s: dict) -> dict:
            req = ctx.reqs_by_id[s["req_id"]]
            sql_pv = ctx.exec_sql_preview(s["snapshot"], s["task_id"])
            rag_c = ctx.rag_context(s["req_id"], s["snapshot"])
            r = chat_call(base_url, api_key, model, _resp_messages(req, rag_c, sql_pv), max_tokens=max_tokens)
            return {
                "concurrency": conc,
                "req_id": s["req_id"],
                "task_id": s["task_id"],
                "elapsed_ms": r["elapsed_ms"],
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"],
                "truncated": r["truncated"],
            }

        if conc == 1:
            recs = [_one(s) for s in todo]
        else:
            with ThreadPoolExecutor(max_workers=conc) as ex:
                recs = list(ex.map(_one, todo))
        wall_s = time.perf_counter() - t_wall0
        with p_jsonl.open("a", encoding="utf-8", newline="\n") as f:
            for rec in recs:
                rec["batch_wall_s"] = round(wall_s, 3)
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                existing[(conc, rec["req_id"])] = rec
        ms_vals = [existing[(conc, s["req_id"])]["elapsed_ms"] for s in chosen]
        print(
            f"  [conc c={conc:2d}] wall={wall_s:5.1f}s | p50={_pct(ms_vals, 50):.1f}ms "
            f"p95={_pct(ms_vals, 95):.1f}ms mean={statistics.fmean(ms_vals):.1f}ms",
            flush=True,
        )

    return [existing[(c, s["req_id"])] for c in (1, 8, 16) for s in chosen]


def build_summary(out_dir: Path, model_slot: str, model_name: str, max_tokens: int) -> dict:
    summary: dict = {"model_slot": model_slot, "served_model": model_name, "max_tokens": max_tokens}

    p_main = out_dir / "main_300.jsonl"
    if p_main.is_file():
        rows = list(io.read_jsonl(p_main))
        p_ms = [r["t_plan_ms"] for r in rows]
        r_ms = [r["t_resp_ms"] for r in rows]
        tot = [r["t_model_total_ms"] for r in rows]
        toks = [r["token_cost"] for r in rows]
        summary["main_300"] = {
            "n": len(rows),
            "plan_p50_ms": round(_pct(p_ms, 50), 3),
            "plan_p95_ms": round(_pct(p_ms, 95), 3),
            "plan_mean_ms": round(statistics.fmean(p_ms), 3),
            "resp_p50_ms": round(_pct(r_ms, 50), 3),
            "resp_p95_ms": round(_pct(r_ms, 95), 3),
            "resp_mean_ms": round(statistics.fmean(r_ms), 3),
            "total_p50_ms": round(_pct(tot, 50), 3),
            "total_p95_ms": round(_pct(tot, 95), 3),
            "total_mean_ms": round(statistics.fmean(tot), 3),
            "token_p50": int(round(_pct([float(x) for x in toks], 50))),
            "token_mean": round(statistics.fmean(toks), 1),
            "token_total": sum(toks),
            "truncated_cnt": sum(1 for r in rows if r["plan"]["truncated"] or r["resp"]["truncated"]),
            "empty_cnt": sum(1 for r in rows if r["plan"]["empty_output"] or r["resp"]["empty_output"]),
        }

    p_br = out_dir / "branch_120.jsonl"
    if p_br.is_file():
        rows = list(io.read_jsonl(p_br))
        f_ms = [r["t_model_full_ms"] for r in rows]
        c_ms = [r["t_model_cache_ms"] for r in rows]
        fp50, cp50 = _pct(f_ms, 50), _pct(c_ms, 50)
        summary["branch_120"] = {
            "n": len(rows),
            "full_p50_ms": round(fp50, 3),
            "cache_p50_ms": round(cp50, 3),
            "saving_p50_pct": round(100.0 * (fp50 - cp50) / max(fp50, 1e-6), 2),
            "truncated_cnt": sum(1 for r in rows if r["truncated"]),
        }

    p_rep = out_dir / "repair_40.jsonl"
    if p_rep.is_file():
        rows = list(io.read_jsonl(p_rep))
        chg = [r for r in rows if r["stratum"] != "doc_only_unchanged"]
        loc_ms = [r["local_repair"]["elapsed_ms"] for r in chg]
        ver_ms = [r["local_verify"]["elapsed_ms"] for r in chg]
        ful_ms = [r["full_regen"]["elapsed_ms"] for r in chg]
        pass_rate = sum(1 for r in chg if r["local_verify"]["dual_pass"]) / max(1, len(chg))
        summary["repair_40"] = {
            "n_total": len(rows),
            "n_changed": len(chg),
            "local_rewrite_p50_ms": round(_pct(loc_ms, 50), 3),
            "local_rewrite_p95_ms": round(_pct(loc_ms, 95), 3),
            "local_rewrite_mean_ms": round(statistics.fmean(loc_ms), 3),
            "dual_verify_p50_ms": round(_pct(ver_ms, 50), 3),
            "dual_verify_p95_ms": round(_pct(ver_ms, 95), 3),
            "dual_verify_mean_ms": round(statistics.fmean(ver_ms), 3),
            "full_regen_p50_ms": round(_pct(ful_ms, 50), 3),
            "full_regen_mean_ms": round(statistics.fmean(ful_ms), 3),
            "local_dual_pass_rate_pct": round(100.0 * pass_rate, 2),
            "fallback_rate_pct": round(100.0 * (1.0 - pass_rate), 2),
        }

    p_pa = out_dir / "plan_adapt_30.jsonl"
    if p_pa.is_file():
        rows = list(io.read_jsonl(p_pa))
        a_ms = [r["adapt_plan_ms"] for r in rows]
        f_ms = [r["full_plan_ms"] for r in rows]
        summary["plan_adapt_30"] = {
            "n": len(rows),
            "adapt_p50_ms": round(_pct(a_ms, 50), 3),
            "adapt_p95_ms": round(_pct(a_ms, 95), 3),
            "adapt_mean_ms": round(statistics.fmean(a_ms), 3),
            "full_plan_p50_ms": round(_pct(f_ms, 50), 3),
            "rework_rate_pct": round(100.0 * sum(1 for r in rows if r["adapt_failed_rework"]) / max(1, len(rows)), 2),
        }

    p_cc = out_dir / "concurrency_c1_8_16.jsonl"
    if p_cc.is_file():
        rows = list(io.read_jsonl(p_cc))
        by_c: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            by_c[int(r["concurrency"])].append(r["elapsed_ms"])
        summary["concurrency"] = {
            f"c{c}": {
                "n": len(vals),
                "p50_ms": round(_pct(vals, 50), 3),
                "p95_ms": round(_pct(vals, 95), 3),
                "mean_ms": round(statistics.fmean(vals), 3),
            }
            for c, vals in sorted(by_c.items())
        }

    io.write_json(out_dir / "suite_summary.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env-file", default=str(ROOT / ".env"))
    ap.add_argument("--model-slot", required=True, help="归档槽位名，如 gemma-4-26b-a4b 或 local-qwen3-8-27b")
    ap.add_argument("--model-name", default="", help="传给 API 的 model 名（缺省读 .env）")
    ap.add_argument("--base-url", default="", help="覆盖 LLM_BASE_URL")
    ap.add_argument("--suites", default="all", help="逗号分隔：probe,main,branch,repair,plan_adapt,concurrency 或 all")
    ap.add_argument("--workers", type=int, default=4, help="并发线程数（main/branch/repair/plan_adapt）")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    env = parse_env_file(Path(args.env_file))
    base_url = args.base_url or os.environ.get("LLM_BASE_URL") or env.get("LLM_BASE_URL", "http://127.0.0.1:8000/v1")
    api_key = os.environ.get("LLM_API_KEY") or env.get("LLM_API_KEY", "")
    model = (
        args.model_name
        or os.environ.get("LLM_MODEL")
        or env.get("LLM_MODEL")
        or env.get("LLM_MODEL_SMALL")
        or env.get("LLM_MODEL_LARGE")
        or args.model_slot
    )

    out_dir = CALIB_MODELS_DIR / args.model_slot
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"=== Full Model Suite | slot={args.model_slot} | model={model} | url={base_url} | max_tokens={args.max_tokens} ===", flush=True)

    ctx = SharedContext()
    want = ["probe", "main", "branch", "repair", "plan_adapt", "concurrency"] if args.suites == "all" else [s.strip() for s in args.suites.split(",")]

    main_by_req: dict[str, dict] = {}
    if (out_dir / "main_300.jsonl").is_file():
        for r in io.read_jsonl(out_dir / "main_300.jsonl"):
            main_by_req[r["req_id"]] = r

    if "probe" in want:
        run_probe(ctx, out_dir, base_url, api_key, model, args.max_tokens)
    if "main" in want:
        rows = run_main_300(ctx, out_dir, base_url, api_key, model, args.max_tokens, args.workers, args.resume)
        main_by_req = {r["req_id"]: r for r in rows}
    if "branch" in want:
        run_branch_120(ctx, out_dir, base_url, api_key, model, args.max_tokens, args.workers, args.resume)
    if "repair" in want:
        run_repair_40(ctx, out_dir, main_by_req, base_url, api_key, model, args.max_tokens, args.workers, args.resume)
    if "plan_adapt" in want:
        run_plan_adapt_30(ctx, out_dir, main_by_req, base_url, api_key, model, args.max_tokens, args.workers, args.resume)
    if "concurrency" in want:
        run_concurrency_c1_8_16(ctx, out_dir, base_url, api_key, model, args.max_tokens, args.resume)

    summary = build_summary(out_dir, args.model_slot, model, args.max_tokens)
    print(f"=== 完成！汇总已写 {out_dir / 'suite_summary.json'} ===", flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
