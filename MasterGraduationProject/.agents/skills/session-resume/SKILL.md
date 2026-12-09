---
name: session-resume
description: >-
  Resume work from a session handoff document. Use when the user asks to continue
  prior work, take over a project, or references SESSION_HANDOFF.md or another
  handoff artifact. Perform a read-only intake, verify the handoff against the
  current repository, summarize the continuation context, and wait for explicit
  approval before editing files, running tests or experiments, or taking other
  consequential actions.
---

# Session Resume

Turn a handoff into a short, verified continuation brief. Treat the handoff as
context, not as proof of the current repository state.

## Contract

- Default handoff: `SESSION_HANDOFF.md` in the project root.
- Start read-only. Do not edit files, run builds, tests, simulations, or experiments,
  use Git write commands, or change external services before the user approves a
  specific action.
- Summarize in chat. Do not create or rewrite a handoff file unless the user asks.
- Respond in the language of the conversation. Preserve established terms and
  project-specific constraints.
- Follow the repository's `AGENTS.md` instructions. Omit hidden reasoning and
  turn-by-turn transcript detail.

## Handoff discovery

1. Use an explicitly supplied path.
2. Otherwise use `SESSION_HANDOFF.md` in the project root.
3. Otherwise use the latest handoff named by the project README or index.
4. Otherwise search for common names such as `*HANDOFF*.md`, `*handoff*.md`, and
   `*交接*.md`.
5. If several candidates are plausible, ask which one to use. Do not silently
   select an old snapshot.

## Intake

Read the complete handoff. If it links to large logs, datasets, or generated
outputs, read only the authoritative entry point and the interpretation needed to
verify the current state.

Extract:

- objective, deliverables, definition of done, and scope;
- completed work and its evidence;
- confirmed decisions, proposals, assumptions, rejected options, and superseded
  options;
- constraints, frozen paths, and red lines;
- authoritative source map;
- open issues, priority confirmations, next actions, and acceptance criteria.

Verify with cheap read-only checks only:

- repository root, branch, and HEAD/commit;
- `git status --short` and relevant dirty paths;
- existence of the named authoritative artifacts and result files;
- stated runtime or baseline facts when they are cheaply observable.

Do not infer current success from an old handoff. Mark every unverified or missing
fact explicitly.

## Reconciliation

Use these rules when sources disagree:

- The current user's explicit instruction controls goals and permissions.
- Currently verified repository and file state controls what is currently true.
- Confirmed handoff decisions and constraints remain binding unless the user or
  direct new evidence overrides them.
- A newer handoff supersedes an older one.
- Proposals and assumptions are context only; they are not executable decisions.

If the handoff and current state conflict, report both, mark the discrepancy, and
do not silently merge them. If an authority path is missing or a decision gate is
open, use `NEEDS_DECISION` or `BLOCKED` instead of guessing.

## Output and approval gate

Use [references/resume-brief.md](references/resume-brief.md) as the output template.
Keep the brief short enough to scan and name evidence locations for substantive
claims.

Status values:

- `READY_FOR_APPROVAL`: intake is complete and no blocking ambiguity was found; the
  agent still waits for approval.
- `NEEDS_DECISION`: user input or a priority confirmation is required.
- `BLOCKED`: a required source or state cannot be verified, or safe continuation is
  impossible.

End with one direct question asking whether to execute the named first action. Do
not start that action in the same turn.

## After approval

Execute only the authorized action. Re-check the handoff's frozen paths and red
lines before touching anything. Prefer the smallest executable step, then run only
the acceptance checks required for that step. Report changed artifacts, commands
and evidence, unresolved gaps, and the next unblocked action.

Never expose credentials, secrets, cookies, private keys, or confidential personal
data. Do not use destructive filesystem or Git operations.

## Copy-paste prompt

```text
使用 $session-resume 接手当前项目。

先完整读取 SESSION_HANDOFF.md，然后只做只读核验：
1. 对照当前 Git HEAD/status 与交接文档记录的基线；
2. 检查交接列出的权威入口、结果文件和论文路径是否存在；
3. 区分 confirmed、proposed、assumption、rejected、superseded 和 unknown；
4. 不修改任何文件，不运行测试或实验，不执行 Git 写操作。

请输出接管摘要：
- 目标与完成标准
- 已完成且已核实的工作
- 当前仓库和工作区状态
- 锁定决策、冻结路径与红线
- 交接文档与当前状态的冲突或过时项
- 第一项可执行动作及其验收标准
- 需要我确认的事项

输出后停止，不要开始执行。只有我明确授权后，才开始第一项动作。
```