---
name: session-handoff
description: >-
  Create a self-contained Markdown handoff document that lets a new agent, thread,
  machine, or tool continue a project without access to the original conversation.
  Use when asked to preserve session context, compact a long conversation for
  continuation, transfer work to another agent or computer, or produce a
  context/handoff document.
---

# Session Handoff

Create a portable continuation pack. A fresh agent must be able to understand the goal, reconstruct the decision chain, locate current artifacts, and execute the next task from the document alone. Optimize for decision completeness and executable continuity; include transcript detail only when it changes future decisions or actions.

## Output contract

- Default to `SESSION_HANDOFF.md` in the current working directory. Honor an explicit path or filename.
- Treat the current conversation as the primary source. Inspect directly referenced files, artifacts, repositories, and command results when available.
- Write in the language of the conversation unless the user requests another language. Preserve established terms and decision-critical wording.
- Make the document portable across machines. Prefer repository-relative paths; use URLs or portable identifiers for external material. Label machine-specific paths.
- Never write credentials, tokens, cookies, private keys, or confidential personal data. Record only environment-variable or secret-manager key names.
- If a required fact cannot be recovered, write `TBD` and list the gap under **Priority confirmations**. Never invent a value.

## Evidence rules

Use the latest explicit user correction for user intent. Use the current filesystem and command results for implemented state, timestamped when observed. If intent and implementation disagree, record both and mark the discrepancy open.

Classify every nontrivial statement:

- **Confirmed**: directly stated by the user or verified in an authoritative source.
- **Proposed**: discussed but not accepted.
- **Assumption**: used temporarily to proceed.
- **Superseded**: replaced by a later decision.
- **Rejected**: explicitly declined.
- **Unknown**: no reliable evidence.

Record rationale and evidence. Omit hidden chain-of-thought. Keep exact user wording only when it defines intent, scope, acceptance criteria, or a correction.

## Workflow

1. **Resolve the handoff scope.** Identify the project or projects, user objective, deliverable, success criteria, constraints, target environment, and whether the user wants session-only or project-wide context. If several projects are active, organize by project and record cross-project dependencies.

2. **Establish the baseline.** Capture the handoff time and time zone, project root, repository branch and commit, dirty or clean status, active worktree, relevant runtimes, and current task state. Use verification commands when they are cheap and available; otherwise mark state as unverified.

3. **Inventory the evidence.** Extract goals, requirements, confirmed decisions, corrections, rejected and superseded options, definitions, exact commands, results, file paths, external dependencies, and unresolved questions. Build a topic coverage list so every substantive discussion has either an outcome or an explicit `No decision`.
   Do not preserve turn-by-turn chatter. Preserve all project-relevant knowledge.

4. **Verify the current state.** Check that referenced artifacts exist. Record implementation status, tests, experiment outcomes, running services, generated outputs, and known failures. Do not infer success from prior claims when current verification is available.

5. **Write the document.** Use [references/handoff-template.md](references/handoff-template.md) as the default structure. Put a 60-second continuation brief first, detailed evidence after. Expand every ambiguous reference such as "this", "above", "the plan", or "the previous version" into a complete name. Link large logs, datasets, and outputs instead of pasting them, while preserving the interpretation a new agent needs.

6. **Audit completeness and continuity.** Require all of the following:
   - A fresh agent can explain the objective, current state, and next action without asking for missing context.
   - Each substantive topic is represented at least once.
   - Decisions, proposals, assumptions, rejected options, and unknowns are visibly separated.
   - Every next action has an order, expected output, acceptance test, and dependency.
   - Every referenced path exists or is marked missing, external, or machine-specific.
   - No sentence relies on the original conversation to identify a person, file, decision, or task.
   - The repository state is current and uncommitted changes are not presented as committed.
   - No secret or private credential is present.

7. **Add a continuation prompt.** End with a copy-paste prompt that tells the new agent to read the handoff, inspect the named sources, preserve settled decisions, begin with the first unblocked action, and report against explicit acceptance criteria.

8. **Deliver.** Return the saved file path, a compact contents map, the top priority confirmations, and any unresolved conflicts. Do not paste the full document into chat unless requested.