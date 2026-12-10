# Domain Review Profiles

Select the profile that matches the user's target artifact, and inject its lenses into the Round 1 prompt skeletons.

---

## Profile 1: Code, Architecture, Refactor & PRs

- **Track A (Macro / Architecture)**: Module boundaries, coupling/cohesion, unnecessary abstractions vs. missing seams, failure blast radius, migration/rollout risk, long-term maintainability.
- **Track B (Rigor / Correctness)**: Edge cases, concurrency/locking/races, state transitions, resource leaks, error handling & rollback, backward compatibility, test gaps and mock-only false confidence.
- **Ground-Truth Auditor (`Deep`)**: Verify all referenced symbols, call sites, config keys, test execution results, and `git diff` scope.
- **Triage Calibration**:
  - `P0`: Data corruption, security/auth bypass, broken contract, deadlock/race, missing rollback, untested critical path.
  - `P1`: Over-engineered abstraction, hidden coupling, suboptimal API ergonomics, missing edge-case tests.
  - `P2`: Naming nitpicks, minor formatting, non-critical comment tweaks.

---

## Profile 2: Debugging, Root-Cause & Incident Diagnosis

- **Track A (Systemic Causality)**: Does the proposed root cause explain ALL observed symptoms and timeline timestamps? Are we treating a downstream symptom instead of the upstream trigger? Are there alternative competing hypotheses?
- **Track B (Verification & Containment)**: Reproduction faithfulness, observability blind spots, side effects of the proposed hotfix under load/retry/partial failure, regression tests that actually prove the fix.
- **Ground-Truth Auditor (`Deep`)**: Cross-check logs, stack traces, metrics, timestamps, git blame/recent commits, and runtime config values against claimed facts.
- **Triage Calibration**:
  - `P0`: Wrong root cause, hotfix hides bug or causes secondary outage, no verifiable reproduction/post-fix check.
  - `P1`: Missing monitoring/guardrail against recurrence, incomplete cleanup of stale state.
  - `P2`: Log wording polish, minor diagnostic script cleanup.

---

## Profile 3: Technical Design, RFC & Engineering Plans

- **Track A (Problem-Solution Fit)**: Are we solving the real bottleneck? Scope vs. ROI, hidden operational cost, simpler strong baseline comparison, migration path, exit criteria when assumptions fail.
- **Track B (Feasibility & Invariants)**: Consistency/durability guarantees, capacity/latency/cost scaling limits, failure recovery semantics, dependency contracts, ambiguous "TBD" steps that block execution.
- **Ground-Truth Auditor (`Deep`)**: Check existing codebase readiness, schema/API compatibility, actual benchmark/telemetry baselines, and sibling specs for contradictions.
- **Triage Calibration**:
  - `P0`: Violated system invariant, unverified core bottleneck assumption, impossible dependency, missing failure mode.
  - `P1`: Missing simpler baseline, weak rollout/rollback criteria, unquantified cost/latency budget.
  - `P2`: Diagram phrasing, section ordering nitpicks.

---

## Profile 4: Academic Papers, Theses & Research Designs

- **Track A (Storyline & Reviewer Defense)**: Central research question alignment, contribution-to-evidence match, narrative coherence from motivation to experiments, novelty boundaries, honest limitation/scope framing, whether two problems are jammed into one section.
- **Track B (Math, Metrics & Falsifiability)**: Mathematical dimension/timescale consistency, baseline fairness (missing strong simple baselines), data leakage / HARKing / selection bias, single primary endpoint clarity, statistical rigor (confidence intervals, clustering, sample size vs. claim strength).
- **Ground-Truth Auditor (`Deep`)**: Verify every cited number, table, figure, reference, and dataset/code script matches disk outputs byte-for-byte with zero fabricated claims.
- **Triage Calibration**:
  - `P0`: Mathematical error, data/eval leakage, headline claim unsupported or contradicted by actual results, unfair baseline comparison.
  - `P1`: Weak narrative transition, missing key ablation or sensitivity check, imprecise boundary statement.
  - `P2`: Sentence-level polish, minor table formatting, citation phrasing.

---

## Profile 5: General Strategy, Product & High-Stakes Decisions

- **Track A (Second-Order Effects & Framing)**: Hidden assumptions, opportunity cost, reversibility (one-way vs. two-way door), stakeholder misalignment, whether the framing omits a cleaner option C.
- **Track B (Pre-Mortem & Execution Reality)**: Concrete failure modes 3–6 months out, resource/timeline bottlenecks, falsifiable leading indicators, fallback triggers.
- **Ground-Truth Auditor (`Deep`)**: Verify constraints, prior commitments, budget/schedule facts, and historical outcomes from available project records.
- **Triage Calibration**:
  - `P0`: Irreversible downside risk, fatal resource/constraint contradiction, decision built on false premise.
  - `P1`: Missing fallback plan, unclear success metrics, unpriced execution friction.
  - `P2`: Presentation wording, slide/memo formatting.
