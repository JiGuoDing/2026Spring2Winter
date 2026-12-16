"""Cross-check numbers shown in the deck against source CSV/JSON and source documents (read-only)."""
import csv, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
HERE = pathlib.Path(__file__).resolve().parent
fails = []
passes = 0


def check(name, ok, detail=""):
    global passes
    if ok:
        passes += 1
    else:
        fails.append(f"{name}: {detail}")


def close(a, b, tol):
    return abs(a - b) <= tol


def rows(p):
    with open(ROOT / p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


html = (HERE / "index.html").read_text(encoding="utf-8")
D = json.loads((HERE / "build_data.json").read_text(encoding="utf-8"))

# --- Experiment 2 against thesis / milestone numbers
E2 = {d["key"]: d for d in D["exp2"]}
exp = {
    "unified_lru_v5": (2552.47, 7549.91, 92.318, 2788.9 / 1000, 1255),
    "fixed_gdsf_avoided": (2185.66, 7797.52, 90.589, 4.747, 2136),
    "unified_gdsf_cover": (1784.48, 6732.47, 90.367, 4.982, 2242),
    "unified_gdsf_global": (1762.06, 6732.47, 90.387, 4.958, 2231),
    "unified_gdsf_group": (1741.99, 6732.47, 90.378, 4.967, 2235),
    "unified_gdsf_residual": (1765.08, 6732.47, 90.356, 4.989, 2245),
    "unified_gdsf_avoided": (1735.18, 6732.46, 90.358, 4.987, 2244),
}
for k, (m, p95, acc, un, un_n) in exp.items():
    e = E2[k]
    check(f"exp2 {k} mean", close(e["mean"], m, 0.006), f'{e["mean"]} vs {m}')
    check(f"exp2 {k} p95", close(e["p95"], p95, 0.011), f'{e["p95"]} vs {p95}')
    check(f"exp2 {k} acc", close(e["acc"], acc, 0.0011), f'{e["acc"]} vs {acc}')
    check(f"exp2 {k} unsafe_n", e["unsafe_n"] == un_n, f'{e["unsafe_n"]} vs {un_n}')
fixed, uni, cover = E2["fixed_gdsf_avoided"]["mean"], E2["unified_gdsf_avoided"]["mean"], E2["unified_gdsf_cover"]["mean"]
check("shared capacity -20.61%", close((fixed - uni) / fixed * 100, 20.61, 0.006), (fixed - uni) / fixed * 100)
check("cost reform -2.76%", close((cover - uni) / cover * 100, 2.76, 0.006), (cover - uni) / cover * 100)
check("cost reform 49.31 ms", close(cover - uni, 49.31, 0.006), cover - uni)
check("shared capacity 450.49 ms", close(fixed - uni, 450.49, 0.006), fixed - uni)
check("ablation global 22.43", close(cover - E2["unified_gdsf_global"]["mean"], 22.43, 0.006))
check("ablation group 42.49", close(cover - E2["unified_gdsf_group"]["mean"], 42.49, 0.006))
check("ablation residual 19.40", close(cover - E2["unified_gdsf_residual"]["mean"], 19.40, 0.006))
check("act calls cover->full", E2["unified_gdsf_cover"]["act"] == 4512 and E2["unified_gdsf_avoided"]["act"] == 2647)
check("resp gen +177", E2["unified_gdsf_avoided"]["resp"] - E2["unified_gdsf_cover"]["resp"] == 177)
bud = D["budget"]
check("budget 1,064,695", bud["bytes"] == 1064695 and bud["peak"] == 4258780)
check("budget = 25% peak", close(bud["peak"] * 0.25, bud["bytes"], 1))
check("fixed quotas sum", sum(bud["fixed"].values()) == bud["bytes"])

# --- Experiment 1
E1 = {d["key"]: d for d in D["exp1"]}
t1 = {
    "v4_exact_only": (19.34, 0.6133, 94.338),
    "v4_ungated_semantic": (64.42, 28.9778, 67.696),
    "v4_fixed_cosine": (63.91, 6.1711, 89.113),
    "v4_route_y_c1": (46.81, 2.2600, 92.807),
    "v5_structure_only": (74.48, 4.9044, 90.244),
    "v5_lightweight_feedback": (50.86, 2.4756, 92.607),
}
for k, (s, mi, a) in t1.items():
    e = E1[k]
    check(f"exp1 {k} safe", close(e["safe"], s, 0.006), e["safe"])
    check(f"exp1 {k} misuse", close(e["misuse"], mi, 0.00006), e["misuse"])
    check(f"exp1 {k} acc", close(e["acc"], a, 0.0015), e["acc"])
red = (E1["v5_structure_only"]["misuse"] - E1["v5_lightweight_feedback"]["misuse"]) / E1["v5_structure_only"]["misuse"] * 100
check("exp1 misuse -49.5%", close(red, 49.5, 0.05), red)

# --- Experiment 3
c = D["exp3_controlled"]
check("exp3 controlled 137/67/54/42", (c["full_calls"], c["base_calls"], c["strong_calls"], c["darp_calls"]) == (137, 67, 54, 42), c)
check("exp3 controlled -69.3% / -37.3%", close((137 - 42) / 137 * 100, 69.3, 0.05) and close((67 - 42) / 67 * 100, 37.3, 0.05))
ls = rows("dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv")
check("exp3 live events 18", len(ls) == 18)
ls = [x for x in ls if x["event_id"].startswith("E")]
common = [x for x in ls if int(x["base_pass_cnt"]) == 3 and int(x["darp_pass_cnt"]) == 3]
check("exp3 14 common events", len(common) == 14, len(common))
f3 = sum(float(x["full_med_calls"]) for x in common) * 3
b3 = sum(float(x["base_med_calls"]) for x in common) * 3
d3 = sum(float(x["darp_med_calls"]) for x in common) * 3
check("exp3 live common 318/198/117", (f3, b3, d3) == (318, 198, 117), (f3, b3, d3))
check("exp3 live -40.9% vs basic", close((198 - 117) / 198 * 100, 40.91, 0.01))
check("exp3 live -63.2% vs full", close((318 - 117) / 318 * 100, 63.21, 0.01))
p = D["exp3_prod"]
check("exp3 prod 22,496/19,494/15,679", round(p["p3_p50_full_med_ms"]) == 22496 and round(p["p3_p50_base_med_ms"]) == 19494 and round(p["p3_p50_darp_med_ms"]) == 15679, p)
check("exp3 prod -30.31%", close((p["p3_p50_full_med_ms"] - p["p3_p50_darp_med_ms"]) / p["p3_p50_full_med_ms"] * 100, 30.31, 0.01))
check("exp3 prod -19.57%", close((p["p3_p50_base_med_ms"] - p["p3_p50_darp_med_ms"]) / p["p3_p50_base_med_ms"] * 100, 19.57, 0.01))

# --- Literal figures must appear in source documents
docs = {
    "thesis": (ROOT / "thesis/ch1/第一章_改后初稿_第五版.md").read_text(encoding="utf-8"),
    "milestone": (ROOT / "design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md").read_text(encoding="utf-8"),
    "attr": (ROOT / "design/research/第五版正式实验复核_2026-12-15/实验二_路径估值增量收益归因.md").read_text(encoding="utf-8"),
}
alltext = "\n".join(docs.values())
literals = [
    "40.08%", "75.55%", "37.79%", "47.82%", "2.15%", "46.99%", "33.35%", "36.45%", "37.08%", "14.92%", "26.66%",
    "18.7%", "52.2%", "50.6%", "33.0%", "60.5%", "2,791", "1,689", "73.0%", "1,102", "805", "264", "347", "46.7%",
    "0.0147", "8.190", "0.0055", "779 B", "354.91", "338.58", "2,226.60", "92.82%", "50.79%", "1,555", "1,583",
    "2,734.55", "2,538.31", "4.36", "62.19", "20.11", "6.32", "0.74", "0.17", "80.27%", "3.65%", "1.20%", "0.40 ms",
    "1,048", "1,021", "1,114", "47.75", "2.2600", "0.0333", "79.849%",
]
literals.remove("1,048")  # not claimed in deck
literals.remove("354.91")  # single-table mean is recomputed from the calibration file below
import collections
cal = [json.loads(l) for l in open(ROOT / "dataset/embeddings/calibration/act_prod_300.jsonl", encoding="utf-8")]
grp = collections.defaultdict(list)
for x in cal:
    grp[x["difficulty"]].append(x["c1_e2e_ms"])
check("calibration counts 91/102/107", (len(grp["single_table"]), len(grp["join"]), len(grp["nested_agg"])) == (91, 102, 107))
check("single_table mean 354.91", close(sum(grp["single_table"]) / 91, 354.91, 0.006))
check("join mean 338.58", close(sum(grp["join"]) / 102, 338.58, 0.006))
check("nested_agg mean 2226.60", close(sum(grp["nested_agg"]) / 107, 2226.60, 0.006))
check("global mean 1016.93", close(sum(x["c1_e2e_ms"] for x in cal) / 300, 1016.93, 0.006))
for lit in literals:
    check(f"literal {lit} in sources", lit in alltext, "missing in thesis/milestone/attribution")
    # also must be used in deck (sanity, except those only in computed charts)
for lit in ["40.08%", "75.55%", "60.5%", "92.82%", "20.61%", "2.76%", "49.31"]:
    check(f"deck shows {lit}", lit in html)

prof = [x for x in rows("exp_motivation/results/m1_stage_costs_profiles.csv") if x["profile_id"].startswith("P3_")][0]
check("profile plan 3179.66", close(float(prof["plan_mean_ms"]), 3179.66, 0.006))
check("profile resp 4265.85", close(float(prof["resp_mean_ms"]), 4265.85, 0.006))
check("profile rag 1862.64", close(float(prof["rag_mean_ms"]), 1862.64, 0.006))
check("profile act 3118.03", close(float(prof["act_mean_ms"]), 3118.03, 0.006))
check("profile e2e 12426.18", close(float(prof["e2e_mean_ms"]), 12426.18, 0.006))
check("profile non-model share 40.08", close(float(prof["non_model_share_pct"]), 40.08, 0.006))
check("example cold = 12426.18", close(float(prof["plan_mean_ms"]) + float(prof["resp_mean_ms"]) + float(prof["rag_mean_ms"]) + float(prof["act_mean_ms"]), 12426.18, 0.01))
check("example with plan+tool cached = 6128.49", close(float(prof["rag_mean_ms"]) + float(prof["resp_mean_ms"]), 6128.49, 0.01))
for lit in ["3,179.66", "4,265.85", "12,426.18", "6,128", "95.33%"]:
    check(f"deck shows {lit}", lit in html)

# --- Hygiene
check("no external requests", not re.search(r'(src|href)\s*=\s*"https?://', html) and "cdn" not in html.lower())
check("no @import / url(http)", "@import" not in html and "url(http" not in html)
for bad in ["SS04", "BC01", "SS02", "SS03"]:
    check(f"no internal code {bad}", bad not in html)

print(f"passed {passes} checks, failed {len(fails)}")
for f in fails:
    print("FAIL", f)
sys.exit(1 if fails else 0)
