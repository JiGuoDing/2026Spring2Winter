# Cowork Record Template (`YYYY-MM-DD_<topic-slug>_codex-cowork.md`)

Use this exact structure when persisting the cowork output to disk (UTF-8 without BOM). Keep every table cell concrete, cite real paths/lines, and never pad with raw prompt transcripts.

```markdown
# <Topic Title> — Codex Cowork Verdict

| Field | Value |
|---|---|
| **Date** | `YYYY-MM-DD` |
| **Mode & Tier** | `critique-debate` / `co-design` / `split-verify` · `Lite` / `Standard` / `Deep` |
| **Domain Profile** | Code & Architecture / Debugging / Design & RFC / Academic & Research / General Decision |
| **Target Scope** | `<file paths, commits, or problem statement>` |
| **Models & Reasoning** | Antigravity Coordinator (+ `research` Auditor if Deep) × Codex `<model-slug>` (`reasoning_effort=<level>`) |
| **Rounds & Status** | `<N>` round(s) · `CONVERGED` / `PARTIAL (User Decision Required)` |

---

## 1. Executive Verdict

<2–4 sentences stating the bottom-line conclusion, overall readiness, and the biggest strategic/technical shift achieved through the collaboration.>

---

## 2. P0 / P1 Dispute Resolution Table

| ID | Sev | Issue | Initial Tension | Decisive Evidence / Reversal | Final Call & Status |
|---|---|---|---|---|---|
| `D1` | `P0` | <short title> | <what Track A/B vs Coordinator argued> | <exact file:line, metric, logic proof, or counter-example> | **<ADOPTED / REJECTED / SYNTHESIZED>** (`CONSENSUS` / `FALSIFIED` / `IRREDUCIBLE_TRADEOFF`) |

---

## 3. Actionable Next Steps

1. **[P0]** <concrete file edit, code fix, experiment, or check + verification criterion>
2. **[P1]** <concrete improvement>

---

## 4. Unresolved Trade-offs Requiring User Decision

*(Omit or write "None — all P0/P1 issues converged." when empty.)*

1. **<Decision Topic>**:
   - **Option A**: <upside / cost>
   - **Option B**: <upside / cost>
   - **Coordinator Recommendation**: <which option and why>

---

## 5. P2 Local Polish Appendix (Quarantined)

- `<file:line or section>`: <one-line actionable polish item>

---

## 6. Round-by-Round Audit Trail

- **Round 1 (Blind Divergence)**: <2–3 bullets summarizing Track A, Track B, and Ground-Truth Auditor key findings>
- **Round 2 (Delta Debate)**: <key concessions, falsifications, and tightened proposals>
- **Round 3 (Final Convergence)** *(if executed)*: <final tie-breakers and termination status>
```
