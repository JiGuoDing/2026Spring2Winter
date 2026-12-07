---
name: codex-cowork
description: >-
  Orchestrate high-reasoning, multi-perspective, multi-round collaboration between
  Antigravity and the local OpenAI Codex CLI (`codex`), with parallel subagent
  support and persistent decision records. Use when the user asks to debate,
  stress-test, co-design, red-team, or cross-verify code, architecture, root-cause
  debugging, RFCs/plans, academic papers, or high-stakes decisions with Codex, or
  invokes `@codex-cowork`. Do not use for simple one-shot `codex` lookups or `codex
  review` diffs (use `local-codex`), and never launch Codex unprompted.
---

# Codex Cowork Protocol

Coordinate deep, objective, macro-first collaboration between Antigravity (Coordinator) and local `codex-cli` across any domain, turning unexamined drafts or designs into verified, decision-ready outcomes.

## Boundary vs. `local-codex` & Guardrails

- **`local-codex` handles transport**: Invoke `codex` strictly through `invoke-codex.ps1` (prefer `<WorkDir>\.agents\skills\local-codex\scripts\invoke-codex.ps1`, falling back to `Join-Path $env:USERPROFILE ".agents\skills\local-codex\scripts\invoke-codex.ps1"`). Never duplicate raw PowerShell workarounds or run single-shot CLI queries through this skill.
- **Explicit trigger only**: Activate only when the user asks for multi-round evaluation, debate, co-design, or cross-verification with Codex (or calls `@codex-cowork`).
- **Read-only by default**: Use `-Sandbox read-only -Ephemeral` in `critique-debate` and `co-design`. Only pass `-Sandbox workspace-write` in `split-verify` when the user explicitly authorizes file edits by Codex; inspect `git diff` and run verification checks afterward.
- **Secrets stay private**: Never inspect, print, or pass `~/.codex/auth.json`, `.env`, tokens, or API keys.

## Collaboration Modes

1. **`critique-debate` (Default)**: Cold-start blind review by parallel Codex tracks → macro-first triage → multi-round adversarial rebuttal → converged verdict.
2. **`co-design`**: Antigravity and Codex independently draft competing architectures/plans from the raw context, red-team each other's failure modes, and synthesize one clean solution.
3. **`split-verify`**: Parallel task division or implement-then-cross-verify (one side writes or diagnoses, the other side adversarially verifies invariants, edge cases, and test results).

## Adaptive Scale Tiers (Default)

Pick the lightest tier that preserves rigor unless the user explicitly overrides depth or round count:

| Tier | When to Use | Parallel Setup | Max Rounds |
|---|---|---|---:|
| **Lite** | Single function, small PR, short memo | 1 Codex dual-altitude critic + Coordinator | 2 |
| **Standard** | Core module, RFC, refactor plan, medium doc | 2 parallel Codex tracks (Macro + Rigor) + Coordinator | 3 |
| **Deep** | Major architecture, thesis/paper chapter, complex incident | 2 parallel Codex tracks + 1 Antigravity `research` fact auditor + Coordinator | 3 |

## 4-Phase Execution Workflow

### Phase 0: Scope, Domain Profile & Max-Reasoning Discovery

1. Clarify the exact target artifact(s) (`files`, `git diff`, or problem brief), goal, and mode.
2. Select the matching lens from [references/profiles.md](./references/profiles.md) (Code/Arch, Debugging, Design/RFC, Academic/Research, or General Decision).
3. Probe active Codex settings once:
   ```powershell
   $helper = if (Test-Path ".agents\skills\local-codex\scripts\invoke-codex.ps1") { ".agents\skills\local-codex\scripts\invoke-codex.ps1" } else { Join-Path $env:USERPROFILE ".agents\skills\local-codex\scripts\invoke-codex.ps1" }
   powershell -NoProfile -ExecutionPolicy Bypass -File $helper -Mode status
   ```
4. **Max-Reasoning Rule**:
   - If `config.toml` already specifies the highest tier (`max`), omit `-ReasoningEffort` to inherit without downgrading. If `config.toml` is lower, pass `-ReasoningEffort max` (falling back to `xhigh`, then `high` only if the selected model rejects `max`).
   - Use the active `config.toml` model by default; if the user requests maximum intelligence and the catalog lists a stronger non-`-eco`/`-mini` variant, pass `-Model <stronger-slug>` and log the exact model + reasoning effort used.
5. Create a scratch folder `<ArtifactDir>/scratch/codex-cowork/<YYYYMMDD-HHMMSS>_<slug>/` for UTF-8 prompts and raw outputs so temporary files never clutter the workspace.

### Phase 1: Round 1 — Blind Parallel Divergence

Load prompt skeletons from [references/prompt-templates.md](./references/prompt-templates.md) and match the user's language:

1. **Cold-Start Raw Reading**: Point Codex directly to files/diffs inside `-WorkDir`. Never feed a biased Coordinator summary in place of primary artifacts.
2. **Parallel Fan-Out**:
   - **Track A (Macro Strategist)**: Audits goal alignment, structural coherence, abstraction boundaries, highest-leverage flaw, and whether we are solving the right problem.
   - **Track B (Rigor & Red-Team)**: Audits invariants, concurrency/state/data-contract edge cases, hidden assumptions, falsifiability, and test/verification gaps. *(In `Lite`, combine A+B into one prompt.)*
   - **Ground-Truth Auditor (`Deep` tier)**: Invoke Antigravity's `research` subagent in parallel to independently verify file paths, line numbers, logs, metrics, and cited constraints.
3. Launch all Round 1 `run_command` calls (`WaitMsBeforeAsync: 5000`, `NotificationTimeoutSeconds: 180`–`300`, writing `-OutputFile` to `scratch/`) and `invoke_subagent` calls together, then **stop calling tools** and wait reactively for completion notifications.

### Phase 2: Round 2–3 — Macro-First Delta Debate & Convergence

Enforce four discipline rules to prevent circular nitpicking and polite sycophancy:

1. **Altitude Lock (`P0 / P1 / P2`)**: Classify every finding from Round 1:
   - `P0`: Structural, correctness, safety, scope, or thesis-breaking flaw.
   - `P1`: Material design trade-off, missing validation, or strong simplification.
   - `P2`: Local wording, formatting, or minor style polish.
   **Quarantine `P2` immediately** — Round 2+ is strictly forbidden from debating `P2`.
2. **Anti-Sycophancy & Burden of Proof**: Ban empty agreement ("good point, I agree"). Any concession MUST cite the concrete code, data, or logical evidence that overturned a prior premise. Any rebuttal MUST supply a falsifiable counter-example or a concretely superior alternative.
3. **Delta Compression**: Never paste full transcripts back to Codex. Send only: (a) the open `P0/P1` dispute ledger, (b) verified ground-truth facts, and (c) Coordinator stance per item (`ADOPT` / `REBUT` / `SYNTHESIZE`).
4. **Explicit Stopping Gates**: Stop early after Round 1 or 2 as soon as every `P0/P1` item settles into one of three terminal states: `CONSENSUS`, `FALSIFIED`, or `IRREDUCIBLE_TRADEOFF` (genuine value/priority choice for the user). Default hard cap is 3 rounds unless the user explicitly asks to continue.

### Phase 3: Mandatory Record Persistence & Decision-First Delivery

1. **Persist Decision Record**: Write a self-contained UTF-8 Markdown file formatted per [references/record-template.md](./references/record-template.md), named `YYYY-MM-DD_<topic-slug>_codex-cowork.md`. Resolve the output directory in order:
   1. User-specified path;
   2. Adjacent `reviews/` folder beside the reviewed artifact if one already exists (e.g., `thesis/ch1/reviews/`);
   3. `<workspace>/docs/cowork/` if `<workspace>/docs/` exists;
   4. `<workspace>/.cowork/`.
   *(If workspace writes are disallowed or read-only, save under `<ArtifactDir>/codex-cowork/` and note the location.)*
2. **Decision-First Chat Response**: Deliver a tight executive brief directly to the user:
   - **Verdict**: 1–2 sentences on overall readiness and the biggest shift from debate;
   - **P0/P1 Resolution Table**: Dispute, decisive evidence/reversal, and final call;
   - **Action Plan**: Prioritized concrete edits or checks;
   - **User Decisions Needed** (only if `IRREDUCIBLE_TRADEOFF` items remain, max 3);
   - Clickable `file:///` link to the persisted cowork record.
   Never dump raw round transcripts into chat.
