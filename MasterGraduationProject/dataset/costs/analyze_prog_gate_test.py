"""Programmatic SQL gate vs LLM DualVerify gate for Stage B (E2B/E4B repair) - 2026-12-10 test.

Reuses the already-collected Stage B repair outputs; the programmatic gate is deterministic,
so no new model calls are needed.

Cost model per pair:
  full_e2e   = RAG + ACT + full_regen_llm
  llm_gate   : small = locate + rewrite + verify; fallback if dual_pass == False
  prog_gate  : small = locate + rewrite (gate is programmatic, ~0 ms); fallback if numeric gold fail
  effective answer = repaired text when no fallback, else full_regen text
"""
import json
import statistics
import sys
from pathlib import Path

COSTS = Path(__file__).resolve().parent
sys.path.insert(0, str(COSTS))
sys.path.insert(0, str(COSTS.parent))
import measure_repair_v2_sql_injected as rv2  # noqa: E402
from common import io  # noqa: E402

SLOTS = ("gemma-4-26b-a4b", "gpt-oss-20b", "qwen3.8-27b-gpu02")
TAGS = {"e4b": "gemma-4-e4b", "e2b": "gemma-4-e2b"}
OUT = COSTS / "repair_v2_hetero_3090"
STRATA = {
    "changed_all_30": lambda r: r["stratum"] != "doc_only_unchanged",
    "local_change_rho_lt_05": lambda r: r["stratum"] == "local_change",
    "major_change_rho_ge_05": lambda r: r["stratum"] == "major_change",
    "doc_only_unchanged": lambda r: r["stratum"] == "doc_only_unchanged",
}
PROFILES = ("prod_rag_gpu_act_c1", "prod_rag_cpu_act_c8")


def load(tag, slot):
    p = OUT / f"hetero_{slot}__by__{tag}.jsonl"
    if not p.is_file():
        return None
    ctx = rv2.RepairV2Context(slot)
    pairs = {p["pair_id"]: p for p in ctx.repair_40}
    rows = []
    for r in io.read_jsonl(p):
        pair = pairs[r["pair_id"]]
        target = rv2.target_snapshot_for_new_ver(int(pair["new_ver"]))
        sql = ctx.exec_sql(target, pair["task_id"])
        cols, tbl = sql.get("columns") or [], sql.get("rows") or []
        local_gold = rv2.evaluate_gold_numeric(r["hetero_local_repair"]["text"], cols, tbl)
        full_gold = rv2.evaluate_gold_numeric(r["full_regen"]["text"], cols, tbl)
        rows.append({
            "event_id": r["event_id"],
            "stratum": r["stratum"],
            "rw_ms": float(r["hetero_local_repair"]["elapsed_ms"]),
            "vf_ms": float(r["hetero_local_verify"]["elapsed_ms"]),
            "full_llm_ms": float(r["full_regen"]["elapsed_ms"]),
            "dual": bool(r["hetero_local_verify"]["dual_pass"]),
            "local_gold": bool(local_gold["gold_num_pass"]),
            "full_gold": bool(full_gold["gold_num_pass"]),
            "local_recall": local_gold["gold_num_recall"],
            "local_matched": local_gold["gold_num_matched"],
            "local_total": local_gold["gold_num_total"],
        })
    return rows


def e2e_components(rec, prof, gate):
    ex = rv2.DEPLOYMENT_EXTRA_MS[prof]
    full_e2e = ex["rag_ms"] + ex["act_ms"] + rec["full_llm_ms"]
    if gate == "llm":
        small = rv2.LOCATE_INDEX_MS + rec["rw_ms"] + rec["vf_ms"]
        fallback = not rec["dual"]
    else:  # programmatic SQL gate
        small = rv2.LOCATE_INDEX_MS + rec["rw_ms"]
        fallback = not rec["local_gold"]
    hetero_e2e = small + (full_e2e if fallback else 0.0)
    effective_gold = rec["local_gold"] if not fallback else rec["full_gold"]
    return hetero_e2e, full_e2e, fallback, effective_gold


def summarize(rows, prof, gate):
    if not rows:
        return None

    def _net(recs):
        pairs = [e2e_components(x, prof, gate) for x in recs]
        return 100.0 * sum(f - h for h, f, _, _ in pairs) / max(1e-6, sum(f for _, f, _, _ in pairs))

    def _acc(recs):
        return 100.0 * sum(1 for x in recs if e2e_components(x, prof, gate)[3]) / len(recs)

    def _fb(recs):
        return 100.0 * sum(1 for x in recs if e2e_components(x, prof, gate)[2]) / len(recs)

    pairs = [e2e_components(x, prof, gate) for x in rows]
    return {
        "n": len(rows),
        "fallback_pct": round(_fb(rows), 1),
        "net_saving_pct": round(_net(rows), 2),
        "net_ci": rv2.event_clustered_bootstrap_ci(rows, _net),
        "effective_gold_pct": round(_acc(rows), 1),
        "effective_gold_ci": rv2.event_clustered_bootstrap_ci(rows, _acc),
        "hetero_e2e_mean_ms": round(statistics.fmean(p[0] for p in pairs), 1),
        "full_e2e_mean_ms": round(statistics.fmean(p[1] for p in pairs), 1),
    }


def main():
    out = {"meta": {"generated": "2026-12-10", "gate_models": list(TAGS), "profiles": list(PROFILES)},
           "results": {}}
    for slot in SLOTS:
        out["results"][slot] = {}
        data = {name: load(tag, slot) for name, tag in TAGS.items()}
        for name, rows in data.items():
            if rows is None:
                continue
            for gate in ("llm", "prog"):
                for prof in PROFILES:
                    for stratum, sel in STRATA.items():
                        sub = [r for r in rows if sel(r)]
                        st = summarize(sub, prof, gate)
                        if not st:
                            continue
                        out["results"][slot].setdefault(f"{name}_{gate}", {})[stratum] = {
                            "profile": prof, **st,
                        }
    (OUT / "hetero_prog_gate_test.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print("=== Stage B: LLM gate vs programmatic SQL gate (local_change ρ<0.5, GPU+c1) ===")
    print(f"{'slot':20} {'repair':5} {'gate':5} {'rw_p50':>7} {'vf_p50':>7} {'fallback%':>10} {'net%':>8} "
          f"{'CI':>18} {'eff_gold%':>9}")
    for slot in SLOTS:
        for name in ("e4b", "e2b"):
            rows = load(TAGS[name], slot)
            if not rows:
                continue
            sub = [r for r in rows if r["stratum"] == "local_change"]
            print(f"{slot:20} {name:5} {'--':>5} {statistics.median(r['rw_ms'] for r in sub):>7.0f} "
                  f"{statistics.median(r['vf_ms'] for r in sub):>7.0f}")
            for gate in ("llm", "prog"):
                st = summarize(sub, "prod_rag_gpu_act_c1", gate)
                ci = st["net_ci"]
                print(f"{'':20} {name:5} {gate:5} {'':>7} {'':>7} {st['fallback_pct']:>10.1f} "
                      f"{st['net_saving_pct']:>+8.2f} [{ci['ci95_lo']:>+6.1f},{ci['ci95_hi']:>+6.1f}] "
                      f"{st['effective_gold_pct']:>9.1f}")

    print("\n=== changed_all_30 ===")
    print(f"{'slot':20} {'repair':5} {'gate':5} {'fallback%':>10} {'net%':>8} {'CI':>18} {'eff_gold%':>9}")
    for slot in SLOTS:
        for name in ("e4b", "e2b"):
            rows = load(TAGS[name], slot)
            if not rows:
                continue
            sub = [r for r in rows if r["stratum"] != "doc_only_unchanged"]
            for gate in ("llm", "prog"):
                st = summarize(sub, "prod_rag_gpu_act_c1", gate)
                ci = st["net_ci"]
                print(f"{slot:20} {name:5} {gate:5} {st['fallback_pct']:>10.1f} {st['net_saving_pct']:>+8.2f} "
                      f"[{ci['ci95_lo']:>+6.1f},{ci['ci95_hi']:>+6.1f}] {st['effective_gold_pct']:>9.1f}")

    print("\n=== CPU+c8 profile (local_change) ===")
    for slot in SLOTS:
        for name in ("e4b", "e2b"):
            rows = load(TAGS[name], slot)
            if not rows:
                continue
            sub = [r for r in rows if r["stratum"] == "local_change"]
            for gate in ("llm", "prog"):
                st = summarize(sub, "prod_rag_cpu_act_c8", gate)
                ci = st["net_ci"]
                print(f"{slot:20} {name:5} {gate:5}: net={st['net_saving_pct']:+.2f}% "
                      f"[{ci['ci95_lo']:+.1f},{ci['ci95_hi']:+.1f}] fallback={st['fallback_pct']:.0f}%")
    print("\nwrote", OUT / "hetero_prog_gate_test.json")


if __name__ == "__main__":
    main()

