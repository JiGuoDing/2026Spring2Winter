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

- `SESSION_HANDOFF.md` in the project root is the default entry point, not proof
  that it is the current one. Run the discovery checks below before reading it.
- Start read-only. Do not edit files, run builds, tests, simulations, or
  experiments, use Git write commands, or change external services before the user
  approves a specific action. Read-only inspection is allowed: Git read commands,
  directory listings, and reading small text or structured files (JSON, CSV,
  JSONL, logs). Do not execute project code, scripts, or notebooks to inspect
  data; mark a value unverified when it cannot be read directly.
- Summarize in chat. Do not create or rewrite a handoff file unless the user asks.
- Keep the brief scannable. Locked decisions and frozen paths may be a separate
  compact list and do not count toward a line budget; evidence stays inline with
  the claim it supports.
- Respond in the language of the conversation. Preserve established terms and
  project-specific constraints.
- Follow the repository's `AGENTS.md` instructions. Omit hidden reasoning and
  turn-by-turn transcript detail.

## Handoff discovery

1. Use an explicitly supplied path.
2. Otherwise prefer `SESSION_HANDOFF.md` in the project root, treating the name as
   a starting point rather than a recency claim.
3. Use the project README or index only as a cross-check. Indexes lag behind
   reality; do not let them override newer artifacts.
4. Before reading, filter candidates: list handoff-like names (`*HANDOFF*.md`,
   `*handoff*.md`, `*交接*.md`) and compare declared generation time, author,
   scope, and machine. File timestamps and `git log -- <path>` are coarse signals:
   a checkout can reset mtimes, and one commit can contain several handoffs.
5. Prefer handoffs whose header declares generation time, author, machine, scope,
   and base commit. When those fields are missing, infer from the body and say so.
6. Read at most two or three candidates: the newest handoff that covers the global
   state, plus a same-day or narrower parallel handoff for cross-check. Do not
   read archives, templates, or unrelated projects' handoffs.
7. If several candidates remain plausible, ask which one to use. Do not silently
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

- repository root, branch, and HEAD/commit, plus commits that recently touched the
  named artifacts;
- `git status --short` and relevant dirty paths;
- existence and size of the named authoritative artifacts and result files;
- stated counts, fields, or baselines that a small text or JSON/CSV read can
  confirm;
- stated environment facts when they are cheaply observable.

Treat environment claims as machine-specific: absolute paths, missing generated
data, hash or line-ending drift, and remote service state belong to the authoring
machine. Re-check them here before repeating them. Report large or binary
artifacts as existence plus size only, and mark their contents unverified with the
reason.

Label substantive claims `[verified: path/commit]`, `[partial: what was checked]`,
or `[unverified: reason]`. Do not infer current success from an old handoff.

## Reconciliation

Use these rules when sources disagree:

- The current user's explicit instruction controls goals and permissions.
- Currently verified repository and file state controls what is currently true.
- Confirmed handoff decisions and constraints remain binding unless the user or
  direct new evidence overrides them.
- A newer handoff supersedes an older handoff with the same scope. A later
  timestamp alone does not make a narrow handoff the current global one; compare
  scope first.
- Proposals and assumptions are context only; they are not executable decisions.

If the handoff and current state conflict, report both, mark the discrepancy, and
do not silently merge them. If an authority path is missing or a decision gate is
open, use `NEEDS_DECISION` or `BLOCKED` instead of guessing.

## Output and approval gate

Use [references/resume-brief.md](references/resume-brief.md) as the output
template. Keep the brief short enough to scan and name evidence locations for
substantive claims. If project instructions add fields, keep this template as the
backbone and add them; follow the user where they conflict.

Status values:

- `READY_FOR_APPROVAL`: intake is complete and no blocking ambiguity was found; the
  agent still waits for approval.
- `NEEDS_DECISION`: user input or a priority confirmation is required.
- `BLOCKED`: a required source or state cannot be verified, or safe continuation is
  impossible.

Close according to the status:

- `READY_FOR_APPROVAL`: end with one direct question asking whether to execute the
  named first action.
- `NEEDS_DECISION`: list the exact decisions as numbered questions so the user can
  answer in one reply; do not invent an action-authorization question.
- `BLOCKED`: name the missing source or failed verification and the single step
  that would unblock it.

Do not start any action in the same turn.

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

先不要默认读取 SESSION_HANDOFF.md，也不要只信 README 的入口标注：
1. 列出候选交接，按文档内声明的生成时间、覆盖范围和作者判断哪份是当前全局最新；
2. 最多精读 2–3 份，其中一份作同源对照，不读归档和模板；
3. 说明你选了哪份、依据是什么、其他候选为什么没选。

然后只做只读核验：
1. 对照当前 Git HEAD/status 与交接记录的基线，区分"已过时"和"真实冲突"；
2. 检查交接引用的权威产物与结果数据是否存在、口径是否一致；交接可能写于另一台机器或克隆，"缺失/不可校验"一类结论要在本机重验；
3. 区分 confirmed、proposed、assumption、rejected、superseded 和 unknown；
4. 不修改任何文件，不运行项目代码、测试或实验，不执行 Git 写操作；二进制或超大文件直接标"未核验"并说明原因。

请按 resume-brief 模板输出接管摘要，每条实质结论标 [已核实]、[部分核实] 或 [未核实: 原因]；篇幅以可扫读为准，冻结路径与锁定决策可单列清单。

输出后停止：READY_FOR_APPROVAL 时只问是否执行第一项动作；NEEDS_DECISION 时只列出待拍板的编号问题；BLOCKED 时说明缺什么、需要哪一步才能解除。
```
