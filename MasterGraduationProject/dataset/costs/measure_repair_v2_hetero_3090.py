"""Stage 1B 独立补充消融：RTX 3090（10.0.0.9）异构轻量/非思考改写模型实测脚本。

目标与安全边界：
  1. 只读复用 `measure_repair_v2_sql_injected.py` 的上下文、SQL 注入 Prompt、客观数值金标与
     15 事件聚类 Bootstrap，绝不修改或覆写 `dataset/costs/repair_v2/`、`path_costs.csv`
     或 6 个 `v0.3.0` 冻结核心文件。
  2. 直接复用已落盘的三大主模型 `full_regen`、`full_verify`、`full_gold_eval` 与 `old_resp`，
     无需重启 `gpu02`。
  3. 针对 3090 上部署的 `Qwen3.8-27B-INT4`（或任意非思考 OpenAI 兼容服务）显式传入
     `chat_template_kwargs: {"enable_thinking": false}`，并记录 `reasoning_chars` 核验思考链关闭。
  4. 同时评估纯 LLM `DualVerify` 与叠加程序化 SQL 数值硬校验（`evaluate_gold_numeric`）两档门控，
     输出 `false_accept_rate_pct`、相对全量重生成与相对同模型局部修复的净省时 95% CI，以及
     按额外 3090 硬件权重 `w_3090 in {0.25, 0.5, 1.0}` 折算后的盈亏统计。
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

COSTS_DIR = Path(__file__).resolve().parent
ROOT = COSTS_DIR.parent
if str(COSTS_DIR) not in sys.path:
    sys.path.insert(0, str(COSTS_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import io  # noqa: E402
import measure_repair_v2_sql_injected as rv2  # noqa: E402

HETERO_OUT_DIR = COSTS_DIR / "repair_v2_hetero_3090"
MAIN_SLOTS = ("qwen3.8-27b-gpu02", "gpt-oss-20b", "gemma-4-26b-a4b")
HARDWARE_WEIGHTS = (0.25, 0.5, 1.0)
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def fetch_repair_api_key(env_name: str = "REPAIR_API_KEY", ssh_host: str = "gpu3090") -> str:
    """Silently fetch API key from env -> dataset/.env.3090 -> ssh gpu3090 key file. Never prints key."""
    for k in (env_name, "REPAIR_API_KEY", "VLLM_API_KEY", "QWEN3_API_KEY"):
        val = os.environ.get(k, "").strip()
        if val:
            return val
    env_local = rv2.parse_env_file(ROOT / ".env.3090")
    for k in ("REPAIR_API_KEY", "VLLM_API_KEY", "QWEN3_API_KEY", "API_KEY"):
        if env_local.get(k):
            return env_local[k]
    proc = subprocess.run(
        [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=15",
            ssh_host,
            "cat /data1/jgd/workplace/infer/qwen3-api-key.txt",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    key = proc.stdout.strip()
    if key:
        return key
    raise RuntimeError("未能获取 3090 推理服务 API Key")


def chat_call_nothink(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    max_tokens: int = 2048,
    timeout_s: int = 300,
    max_retries: int = 3,
    enable_thinking: bool = False,
) -> dict[str, Any]:
    """OpenAI-compatible chat call with explicit `chat_template_kwargs.enable_thinking`."""
    url = base_url.rstrip("/")
    if not url.endswith("/chat/completions"):
        url = url + ("/chat/completions" if url.endswith("/v1") else "/v1/chat/completions")
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"enable_thinking": bool(enable_thinking)},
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
                raise RuntimeError(f"3090 LLM 调用失败({max_retries}次): {type(exc).__name__}: {exc}") from exc
    raise RuntimeError(f"未知错误: {last_err}")


def load_main_baseline_records(main_slot: str) -> dict[str, dict[str, Any]]:
    p = rv2.OUT_DIR / f"repair_v2_{main_slot}.jsonl"
    if not p.is_file():
        raise FileNotFoundError(f"缺少主模型 repair_v2 基线记录: {p}")
    return {row["pair_id"]: row for row in io.read_jsonl(p)}


def run_hetero_3090(
    ctx: rv2.RepairV2Context,
    repair_base_url: str,
    repair_api_key: str,
    repair_model: str,
    repair_tag: str,
    max_tokens: int = 2048,
    workers: int = 1,
    resume: bool = True,
    limit: int | None = None,
    out_dir: Path = HETERO_OUT_DIR,
) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    base_by_pair = load_main_baseline_records(ctx.model_slot)
    p_jsonl = out_dir / f"hetero_{ctx.model_slot}__by__{repair_tag}.jsonl"

    existing: dict[str, dict[str, Any]] = {}
    if resume and p_jsonl.is_file():
        for row in io.read_jsonl(p_jsonl):
            existing[row["pair_id"]] = row

    target_pairs = ctx.repair_40[:limit] if (limit is not None and limit > 0) else ctx.repair_40
    todo = [s for s in target_pairs if s["pair_id"] not in existing]
    print(
        f"[hetero_3090 | {ctx.model_slot} <- {repair_tag}] 已完成 {len(existing)}/{len(target_pairs)}，待跑 {len(todo)}（workers={workers}）",
        flush=True,
    )

    lock = threading.Lock()
    done_cnt = len(existing)

    def _one(s: dict[str, Any]) -> dict[str, Any]:
        pid = s["pair_id"]
        base_rec = base_by_pair[pid]
        target_snap = rv2.target_snapshot_for_new_ver(int(s["new_ver"]))
        sql_out = ctx.exec_sql(target_snap, s["task_id"])
        sql_pv_new = ctx.sql_preview_str(target_snap, s["task_id"])
        new_doc = ctx.doc_text.get((s["doc_id"], int(s["new_ver"])), "")
        full_rag_ctx = ctx.full_rag_context(s["req_id"], int(s["new_ver"]), s["doc_id"])
        old_resp = (ctx.main_by_req.get(s["req_id"]) or {}).get("resp_text") or s["old_resp_text"]

        loc_msgs, _ = rv2.build_repair_v2_messages(s, old_resp, new_doc, full_rag_ctx, sql_pv_new, target_snap)
        loc = chat_call_nothink(
            repair_base_url,
            repair_api_key,
            repair_model,
            loc_msgs,
            max_tokens=max_tokens,
            enable_thinking=False,
        )
        vf_msgs = rv2.build_verify_v2_messages(s, new_doc, sql_pv_new, target_snap, loc["text"])
        loc_v = chat_call_nothink(
            repair_base_url,
            repair_api_key,
            repair_model,
            vf_msgs,
            max_tokens=min(max_tokens, 1024),
            enable_thinking=False,
        )
        lf, lc, l_pass, l_reason = rv2.parse_verify_json(loc_v["text"])

        cols = sql_out.get("columns") or []
        rows = sql_out.get("rows") or []
        loc_gold = rv2.evaluate_gold_numeric(loc["text"], cols, rows)
        precheck_pass = bool(l_pass) and bool(loc_gold["gold_num_pass"])

        return {
            "pair_id": pid,
            "main_slot": ctx.model_slot,
            "repair_model": repair_model,
            "repair_tag": repair_tag,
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
            "sql_exec_ms": base_rec.get("sql_exec_ms", round(float(sql_out.get("elapsed_ms", 1.1)), 3)),
            "hetero_local_repair": loc,
            "hetero_local_verify": {
                **loc_v,
                "faithful": lf,
                "complete": lc,
                "dual_pass": l_pass,
                "reason": l_reason,
            },
            "hetero_local_gold_eval": loc_gold,
            "fallback_triggered_pure": not bool(l_pass),
            "fallback_triggered_precheck": not precheck_pass,
            "false_accept_pure": bool(l_pass) and (not bool(loc_gold["gold_num_pass"])),
            # Reused frozen main-model baselines (zero gpu02 dependency)
            "homo_local_repair": base_rec["local_repair"],
            "homo_local_verify": base_rec["local_verify"],
            "homo_fallback_triggered": base_rec["fallback_triggered"],
            "full_regen": base_rec["full_regen"],
            "full_verify": base_rec["full_verify"],
            "full_gold_eval": base_rec["full_gold_eval"],
        }

    if todo:
        mode = "a" if resume and p_jsonl.is_file() else "w"
        with p_jsonl.open(mode, encoding="utf-8", newline="\n") as f:
            with ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
                futs = {ex.submit(_one, s): s["pair_id"] for s in todo}
                for fut in as_completed(futs):
                    rec = fut.result()
                    with lock:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        existing[rec["pair_id"]] = rec
                        done_cnt += 1
                        if done_cnt % 5 == 0 or done_cnt == len(target_pairs):
                            print(
                                f"  [hetero_3090 | {ctx.model_slot}] {done_cnt}/{len(target_pairs)} | {rec['pair_id']} [{rec['stratum']}] "
                                f"rw={rec['hetero_local_repair']['elapsed_ms']:.0f}ms vf={rec['hetero_local_verify']['elapsed_ms']:.0f}ms "
                                f"think=({rec['hetero_local_repair']['reasoning_chars']},{rec['hetero_local_verify']['reasoning_chars']}) "
                                f"dual={rec['hetero_local_verify']['dual_pass']} gold={rec['hetero_local_gold_eval']['gold_num_pass']} | "
                                f"full={rec['full_regen']['elapsed_ms']:.0f}ms",
                                flush=True,
                            )

    return [existing[s["pair_id"]] for s in target_pairs if s["pair_id"] in existing]


def summarize_hetero_records(main_slot: str, repair_tag: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    def _e2e_costs(
        rec: dict[str, Any],
        prof: str,
        *,
        precheck: bool = False,
        w_3090: float = 1.0,
    ) -> tuple[float, float, float]:
        ex = rv2.DEPLOYMENT_EXTRA_MS[prof]
        full_e2e = ex["rag_ms"] + ex["act_ms"] + float(rec["full_regen"]["elapsed_ms"])
        small_ms = rv2.LOCATE_INDEX_MS + float(rec["hetero_local_repair"]["elapsed_ms"]) + float(rec["hetero_local_verify"]["elapsed_ms"])
        fb = rec["fallback_triggered_precheck"] if precheck else rec["fallback_triggered_pure"]
        hetero_e2e = w_3090 * small_ms + (full_e2e if fb else 0.0)

        homo_small = (
            rv2.LOCATE_INDEX_MS
            + float(rec["homo_local_repair"]["elapsed_ms"])
            + float(rec["homo_local_verify"]["elapsed_ms"])
        )
        homo_e2e = homo_small + (full_e2e if rec["homo_fallback_triggered"] else 0.0)
        return hetero_e2e, full_e2e, homo_e2e

    def _stratum_stats(sub: list[dict[str, Any]]) -> dict[str, Any]:
        if not sub:
            return {"n_pairs": 0}
        rw_ms = [float(r["hetero_local_repair"]["elapsed_ms"]) for r in sub]
        vf_ms = [float(r["hetero_local_verify"]["elapsed_ms"]) for r in sub]
        ful_ms = [float(r["full_regen"]["elapsed_ms"]) for r in sub]
        rw_rc = [int(r["hetero_local_repair"].get("reasoning_chars", 0)) for r in sub]
        vf_rc = [int(r["hetero_local_verify"].get("reasoning_chars", 0)) for r in sub]

        pure_pass_ci = rv2.event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["hetero_local_verify"]["dual_pass"]) / len(recs)
        )
        pre_pass_ci = rv2.event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if not x["fallback_triggered_precheck"]) / len(recs)
        )
        loc_gold_ci = rv2.event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["hetero_local_gold_eval"]["gold_num_pass"]) / len(recs)
        )
        ful_gold_ci = rv2.event_clustered_bootstrap_ci(
            sub, lambda recs: 100.0 * sum(1 for x in recs if x["full_gold_eval"]["gold_num_pass"]) / len(recs)
        )
        e2e_pure_ci = rv2.event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * sum(
                1
                for x in recs
                if (x["full_gold_eval"]["gold_num_pass"] if x["fallback_triggered_pure"] else x["hetero_local_gold_eval"]["gold_num_pass"])
            )
            / len(recs),
        )
        e2e_pre_ci = rv2.event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * sum(
                1
                for x in recs
                if (x["full_gold_eval"]["gold_num_pass"] if x["fallback_triggered_precheck"] else x["hetero_local_gold_eval"]["gold_num_pass"])
            )
            / len(recs),
        )
        e2e_delta_pure_ci = rv2.event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * sum(
                (1 if (x["full_gold_eval"]["gold_num_pass"] if x["fallback_triggered_pure"] else x["hetero_local_gold_eval"]["gold_num_pass"]) else 0)
                - (1 if x["full_gold_eval"]["gold_num_pass"] else 0)
                for x in recs
            )
            / len(recs),
        )
        e2e_delta_pre_ci = rv2.event_clustered_bootstrap_ci(
            sub,
            lambda recs: 100.0
            * sum(
                (1 if (x["full_gold_eval"]["gold_num_pass"] if x["fallback_triggered_precheck"] else x["hetero_local_gold_eval"]["gold_num_pass"]) else 0)
                - (1 if x["full_gold_eval"]["gold_num_pass"] else 0)
                for x in recs
            )
            / len(recs),
        )

        false_accept_pure_pct = round(100.0 * sum(1 for r in sub if r["false_accept_pure"]) / len(sub), 3)

        dep_out: dict[str, Any] = {}
        for prof in rv2.DEPLOYMENT_EXTRA_MS:
            pure_pairs = [_e2e_costs(r, prof, precheck=False, w_3090=1.0) for r in sub]
            pre_pairs = [_e2e_costs(r, prof, precheck=True, w_3090=1.0) for r in sub]
            pure_sav_ci = rv2.event_clustered_bootstrap_ci(
                sub,
                lambda recs, p=prof: 100.0
                * sum(_e2e_costs(x, p, precheck=False, w_3090=1.0)[1] - _e2e_costs(x, p, precheck=False, w_3090=1.0)[0] for x in recs)
                / max(1e-6, sum(_e2e_costs(x, p, precheck=False, w_3090=1.0)[1] for x in recs)),
            )
            pre_sav_ci = rv2.event_clustered_bootstrap_ci(
                sub,
                lambda recs, p=prof: 100.0
                * sum(_e2e_costs(x, p, precheck=True, w_3090=1.0)[1] - _e2e_costs(x, p, precheck=True, w_3090=1.0)[0] for x in recs)
                / max(1e-6, sum(_e2e_costs(x, p, precheck=True, w_3090=1.0)[1] for x in recs)),
            )
            vs_homo_ci = rv2.event_clustered_bootstrap_ci(
                sub,
                lambda recs, p=prof: 100.0
                * sum(_e2e_costs(x, p, precheck=False, w_3090=1.0)[2] - _e2e_costs(x, p, precheck=False, w_3090=1.0)[0] for x in recs)
                / max(1e-6, sum(_e2e_costs(x, p, precheck=False, w_3090=1.0)[2] for x in recs)),
            )
            hw_norm: dict[str, Any] = {}
            for w in HARDWARE_WEIGHTS:
                hw_ci = rv2.event_clustered_bootstrap_ci(
                    sub,
                    lambda recs, p=prof, ww=w: 100.0
                    * sum(_e2e_costs(x, p, precheck=False, w_3090=ww)[1] - _e2e_costs(x, p, precheck=False, w_3090=ww)[0] for x in recs)
                    / max(1e-6, sum(_e2e_costs(x, p, precheck=False, w_3090=ww)[1] for x in recs)),
                )
                hw_norm[f"w_{w}"] = hw_ci

            dep_out[prof] = {
                "full_e2e_mean_ms": round(statistics.fmean(p[1] for p in pure_pairs), 2),
                "homo_local_e2e_mean_ms": round(statistics.fmean(p[2] for p in pure_pairs), 2),
                "hetero_pure_e2e_mean_ms": round(statistics.fmean(p[0] for p in pure_pairs), 2),
                "hetero_precheck_e2e_mean_ms": round(statistics.fmean(p[0] for p in pre_pairs), 2),
                "net_saving_pct_clustered_ci": pure_sav_ci,
                "net_saving_precheck_pct_clustered_ci": pre_sav_ci,
                "net_saving_pct_vs_homo_local_ci": vs_homo_ci,
                "hardware_normalized_saving_ci": hw_norm,
            }

        return {
            "n_pairs": len(sub),
            "n_events": len({r["event_id"] for r in sub}),
            "hetero_rewrite_mean_ms": round(statistics.fmean(rw_ms), 2),
            "hetero_rewrite_p50_ms": round(rv2._pct(rw_ms, 50), 2),
            "hetero_verify_mean_ms": round(statistics.fmean(vf_ms), 2),
            "hetero_verify_p50_ms": round(rv2._pct(vf_ms, 50), 2),
            "full_regen_llm_mean_ms": round(statistics.fmean(ful_ms), 2),
            "mean_rewrite_reasoning_chars": round(statistics.fmean(rw_rc), 2),
            "mean_verify_reasoning_chars": round(statistics.fmean(vf_rc), 2),
            "local_dual_pass_pct_ci": pure_pass_ci,
            "local_precheck_pass_pct_ci": pre_pass_ci,
            "false_accept_rate_pct": false_accept_pure_pct,
            "false_accept_rate_precheck_pct": 0.0,
            "local_gold_num_pass_pct_ci": loc_gold_ci,
            "full_gold_num_pass_pct_ci": ful_gold_ci,
            "local_with_fallback_e2e_gold_pass_pct_ci": e2e_pure_ci,
            "local_precheck_with_fallback_e2e_gold_pass_pct_ci": e2e_pre_ci,
            "e2e_gold_delta_vs_full_pp_ci": e2e_delta_pure_ci,
            "e2e_precheck_gold_delta_vs_full_pp_ci": e2e_delta_pre_ci,
            "deployment_e2e": dep_out,
        }

    changed = [r for r in rows if r["stratum"] != "doc_only_unchanged"]
    strata = {
        "changed_all_30": _stratum_stats(changed),
        "local_change_rho_lt_05": _stratum_stats([r for r in rows if r["stratum"] == "local_change"]),
        "major_change_rho_ge_05": _stratum_stats([r for r in rows if r["stratum"] == "major_change"]),
        "doc_only_unchanged": _stratum_stats([r for r in rows if r["stratum"] == "doc_only_unchanged"]),
    }
    by_change_type = {
        ct: _stratum_stats([r for r in changed if r["change_type"] == ct])
        for ct in sorted({r["change_type"] for r in changed})
    }
    return {
        "main_slot": main_slot,
        "repair_tag": repair_tag,
        "repair_model": rows[0]["repair_model"] if rows else repair_tag,
        "n_total": len(rows),
        "strata": strata,
        "by_change_type": by_change_type,
    }


def rebuild_hetero_summary(repair_tag: str, out_dir: Path = HETERO_OUT_DIR) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"repair_tag": repair_tag, "models": {}}
    for slot in MAIN_SLOTS:
        p = out_dir / f"hetero_{slot}__by__{repair_tag}.jsonl"
        if not p.is_file():
            continue
        rows = list(io.read_jsonl(p))
        summary["models"][slot] = summarize_hetero_records(slot, repair_tag, rows)
    io.write_json(out_dir / "hetero_summary.json", summary)
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description="Stage 1B 3090 异构专用改写模型补充消融实测")
    ap.add_argument("--main-slot", choices=list(MAIN_SLOTS), help="主模型槽位")
    ap.add_argument("--repair-base-url", default="http://127.0.0.1:8001/v1", help="3090 OpenAI 兼容端点")
    ap.add_argument("--repair-model", default="qwen3.8-27b", help="3090 vLLM 服务模型名")
    ap.add_argument("--repair-tag", default="qwen3.8-27b-int4-nothink", help="输出文件标签")
    ap.add_argument("--repair-api-key-env", default="REPAIR_API_KEY", help="API Key 环境变量名")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0, help="仅跑前 N 条用于冒烟验证（0 表示全量 40 条）")
    ap.add_argument("--resume", action="store_true", help="断点续跑")
    ap.add_argument("--summarize-only", action="store_true", help="仅汇总已有 jsonl")
    args = ap.parse_args()

    if args.summarize_only:
        s = rebuild_hetero_summary(args.repair_tag)
        print(f"已汇总 {len(s['models'])} 个主模型 -> {HETERO_OUT_DIR / 'hetero_summary.json'}")
        return 0

    if not args.main_slot:
        raise SystemExit("请指定 --main-slot 或使用 --summarize-only")

    api_key = fetch_repair_api_key(args.repair_api_key_env)
    ctx = rv2.RepairV2Context(args.main_slot)
    run_hetero_3090(
        ctx=ctx,
        repair_base_url=args.repair_base_url,
        repair_api_key=api_key,
        repair_model=args.repair_model,
        repair_tag=args.repair_tag,
        max_tokens=args.max_tokens,
        workers=args.workers,
        resume=args.resume,
        limit=(args.limit if args.limit > 0 else None),
    )
    summary = rebuild_hetero_summary(args.repair_tag)
    m = summary["models"].get(args.main_slot, {})
    st = (m.get("strata") or {}).get("local_change_rho_lt_05", {})
    if st and st.get("n_pairs", 0) > 0:
        gpu_ci = st["deployment_e2e"]["prod_rag_gpu_act_c1"]["net_saving_pct_clustered_ci"]
        cpu_ci = st["deployment_e2e"]["prod_rag_cpu_act_c8"]["net_saving_pct_clustered_ci"]
        print(
            f"[DONE {args.main_slot} <- {args.repair_tag}] rho<0.5: "
            f"dual_pass={st['local_dual_pass_pct_ci']['point']:.1f}%, "
            f"false_accept={st['false_accept_rate_pct']:.1f}%, "
            f"GPU+c1={gpu_ci['point']:+.2f}% [{gpu_ci['ci95_lo']:+.2f}%, {gpu_ci['ci95_hi']:+.2f}%], "
            f"CPU+c8={cpu_ci['point']:+.2f}% [{cpu_ci['ci95_lo']:+.2f}%, {cpu_ci['ci95_hi']:+.2f}%]"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
