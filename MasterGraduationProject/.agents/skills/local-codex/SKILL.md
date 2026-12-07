---
name: local-codex
description: >-
  Invoke and coordinate with the user's local OpenAI Codex CLI (`codex`) on Windows.
  Use when the user asks to delegate a task to Codex, get a second-opinion review on
  code, papers, or plans, run git diff reviews via `codex review`, inspect local
  Codex models/config, or execute workflows that rely on `~/.codex/skills`.
  For multi-round adversarial debate, parallel co-design, or cross-verification with
  persistent decision records, use `codex-cowork` instead.
  Do not invoke Codex unprompted unless the user explicitly requests it or has
  agreed to an ongoing delegation rule.
---

# Local Codex CLI Integration

Coordinate safely and reliably with the user's local `codex-cli` through the bundled
PowerShell helper script [invoke-codex.ps1](./scripts/invoke-codex.ps1).

## When to Use (and Guardrails)

- **Explicit or agreed trigger only**: Never run Codex unprompted. Invoke it only when the user asks to use Codex or when an explicit workflow agreement is in place.
- **Default to read-only**: Use `-Sandbox read-only -Ephemeral` for reviews, diagnoses, Q&A, and second opinions so Codex cannot modify files or clutter saved sessions.
- **Scoped writes only on request**: Pass `-Sandbox workspace-write` only when the user explicitly wants Codex to edit files in the workspace. Always inspect `git diff` / modified files and run relevant checks yourself afterward.
- **Never bypass sandbox**: Do not pass `--dangerously-bypass-approvals-and-sandbox` unless the user explicitly asks for it.
- **Keep secrets private**: Never inspect or print API keys, tokens, or `~/.codex/auth.json`.

## Local Environment Facts (Windows)

- **Use the standalone npm CLI (`codex`)**: The Microsoft Store MSIX binary under `WindowsApps\OpenAI.Codex_*\app\resources\codex.exe` fails with `Access is denied` from terminal shells; always invoke `codex` from `PATH` via the helper script.
- **`Not logged in` is expected**: `codex login status` only checks OpenAI first-party auth and reports `Not logged in` when `model_provider = "custom"` (e.g., cc-switch). Use `-Mode status` to verify availability instead.
- **Always use the helper script**: On Windows PowerShell 5.1, direct `codex exec "<prompt>"` calls can hang waiting for stdin or garble non-ASCII/Chinese text as GBK (`cp936`). [invoke-codex.ps1](./scripts/invoke-codex.ps1) configures UTF-8 without BOM, pipes prompts via stdin (`-`), and extracts clean final answers via `-o`.

## Core Workflows

Invoke the helper with PowerShell 5.1 (prefer the workspace copy, falling back to the user profile copy):

```powershell
$helper = if (Test-Path ".agents\skills\local-codex\scripts\invoke-codex.ps1") { ".agents\skills\local-codex\scripts\invoke-codex.ps1" } else { Join-Path $env:USERPROFILE ".agents\skills\local-codex\scripts\invoke-codex.ps1" }
powershell -NoProfile -ExecutionPolicy Bypass -File $helper <args>
```

### 1. Check Status, Active Model, and Catalog

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $helper -Mode status
```

### 2. Read-Only Second-Opinion Review or Analysis

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode exec -Sandbox read-only -Ephemeral `
  -WorkDir "<workspace-path>" `
  -Prompt "Review the implementation in src/foo.py for edge cases and concurrency bugs."
```

### 3. Long or Multi-Line Prompts (UTF-8 File)

Write the prompt as UTF-8 (for example in the conversation's `scratch/` directory, never inside the workspace repo) and pass `-PromptFile`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode exec -Sandbox read-only -Ephemeral `
  -WorkDir "<workspace-path>" `
  -PromptFile "<path-to-utf8-prompt.txt>"
```

### 4. Git Diff Code Review (`codex review`)

```powershell
# Review uncommitted (staged, unstaged, untracked) changes
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode review -WorkDir "<repo-path>" -Uncommitted

# Review against a base branch or specific commit with custom focus
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode review -WorkDir "<repo-path>" -Base main -Prompt "Focus on error handling and test coverage."
```

### 5. Scoped Workspace Edits

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode exec -Sandbox workspace-write `
  -WorkDir "<workspace-path>" `
  -Prompt "Implement X in file Y following Z. Do not modify other files."
```

After Codex exits with code `0`, verify the resulting diff and run tests before reporting completion.

### 6. Temporary Model / Reasoning Override and `~/.codex/skills`

- Override the default `config.toml` model or reasoning effort without modifying user config:
  - `-Model "deepseek-v4.1-flash"` (or any slug shown by `-Mode status`)
  - `-ReasoningEffort max` (`low` | `medium` | `high` | `xhigh` | `max`; omit to inherit `config.toml`)
- To leverage the user's installed `~/.codex/skills` (such as paper-polish or review workflows), explicitly name the target skill or workflow and target files in `-Prompt` / `-PromptFile`.
- Pass `-Image "<path>"` (one or more paths) in `-Mode exec` to attach screenshots or figures, or `-RawOutput` to inspect the full Codex execution transcript.

## Async Execution Guidance

Codex runs can take 30–180+ seconds depending on reasoning effort and task size. When launching via `run_command`:
- Set `WaitMsBeforeAsync: 5000` (or `10000`) and `NotificationTimeoutSeconds: 180` (up to `300` for large edits/reviews).
- Wait reactively for the background completion notification rather than polling task logs in a loop.
