# Prompt Skeletons & Invocation Helpers

Match the prompt language to the user's conversation language (Chinese or English). Write prompts as UTF-8 without BOM inside `<ArtifactDir>/scratch/codex-cowork/...` — never inside the repository workspace.

---

## 1. PowerShell 5.1 Batch Launch Pattern

```powershell
$workDir = "<ABS_WORKDIR>"
$projectHelper = Join-Path $workDir ".agents\skills\local-codex\scripts\invoke-codex.ps1"
$helper = if (Test-Path $projectHelper) { $projectHelper } else { Join-Path $env:USERPROFILE ".agents\skills\local-codex\scripts\invoke-codex.ps1" }
$scratch = "<ABS_ARTIFACT_DIR>\scratch\codex-cowork\<RUN_ID>"
New-Item -ItemType Directory -Force -Path $scratch | Out-Null

# Omit -ReasoningEffort when config.toml already sets "max"; otherwise pass -ReasoningEffort max
powershell -NoProfile -ExecutionPolicy Bypass -File $helper `
  -Mode exec -Sandbox read-only -Ephemeral `
  -WorkDir $workDir `
  -PromptFile "$scratch\r1_track_a_prompt.txt" `
  -OutputFile "$scratch\r1_track_a_out.md"
```

Run Track A, Track B, and (in `Deep` tier) `invoke_subagent(TypeName="research")` in parallel in the same turn, then stop calling tools and wait for completion notifications.

---

## 2. Round 1 — Blind Review (`critique-debate` Mode)

### Track A: Macro & Strategic Critic

```markdown
你正在以【宏观架构与战略评审专家】身份，对目标工作执行独立冷启动盲审（仅只读核查，不修改文件）。

[评审目标]
<列出必须直接阅读的文件路径、git commit/diff 范围或问题背景>

[领域透镜（取自 profiles.md）]
<粘贴对应 Profile 的 Track A 焦点>

[硬性规则]
1. 必须亲自读取工作区原始文件/代码/数据再下判断，禁止只凭猜测评价；每条关键批评必须附带具体文件与行号或可核查证据。
2. 保持高度敏感与宏观判断力：优先追问“整体结构、核心假设、ROI、是否解错了问题、最大反直觉盲区”，不要陷入零碎修辞或微调。
3. 反阿谀原则：禁止礼貌客套或空泛夸奖；有问题直说，哪怕会推翻当前主方案。
4. 按 P0（阻断性/结构性硬伤）/ P1（实质性改进空间）/ P2（局部微调）严格分级。每条必须包含：[编号] [分级] [定位] [核心缺陷与反例] [可执行重构建议]。

[输出格式]
1. 一句话宏观判断（当前方案最致命的强点与弱点各一）
2. P0 问题清单（不超过 5 条）
3. P1 问题清单（不超过 5 条）
4. P2 局部列表（每条一行，不展开论证）
```

### Track B: Rigor, Edge-Case & Falsification Red-Team

```markdown
你正在以【严密性与可证伪性红队专家】身份，对目标工作执行独立冷启动盲审（仅只读核查，不修改文件）。

[评审目标]
<列出必须直接阅读的文件路径、git commit/diff 范围或问题背景>

[领域透镜（取自 profiles.md）]
<粘贴对应 Profile 的 Track B 焦点>

[硬性规则]
1. 必须亲自查验原始代码、公式、脚本、契约或数据，给出精确的文件路径、符号名或数值反例。
2. 重点搜寻：隐含前提失效、时标/量纲/状态不变量漏洞、边界条件与并发故障、基线不公平、数据或信息泄漏、无法证伪的断言。
3. 反阿谀原则：用可验证事实说话；若核心前提不成立，直接给出最小反例或证伪推理。
4. 按 P0 / P1 / P2 分级，每条写清：[编号] [分级] [依据位置] [失效机理/反例] [最低修复成本方案]。

[输出格式]
1. 严密性底线结论（当前是否可上线/可采信/可投稿，若否指出核心阻塞项）
2. P0 漏洞清单
3. P1 边界与补充清单
4. P2 局部列表（每条一行）
```

### Lite Tier Combined Critic

Combine Track A + Track B lenses into a single prompt, cap total output at 5 P0/P1 items + brief P2 list, and enforce the same evidence + anti-sycophancy rules.

---

## 3. Round 1 — `co-design` & `split-verify` Modes

### `co-design` Independent Proposal Prompt

```markdown
任务目标：<清晰陈述问题、硬约束、可用资产与成功标准>
请先直接阅读工作区现有材料（<路径清单>），在**不看我方草案**的前提下独立给出你的最佳方案：
1. 核心架构/方案骨架与关键权衡（给出备选路线及为何淘汰它们）；
2. 明确的不变量、接口契约与最容易失败的 3 个风险点；
3. 最小可执行验证路径（如何用最低成本证伪或证实本方案）。
```

### `split-verify` Cross-Verification Prompt

```markdown
我方已完成以下改动/诊断：<列出改动文件、关键假设与已跑测试命令>。
请你以对抗性验收者身份直接审查仓库状态与测试输出（禁止轻信我方总结）：
1. 逐项核对边界条件、并发/状态残留、回归风险与遗漏的测试场景；
2. 给出可触发缺陷的具体输入或状态序列；
3. 给出明确的 VERDICT：PASS / PASS_WITH_RISKS / BLOCK（附阻断 P0 项）。
```

---

## 4. Antigravity `research` Subagent (Neutral Ground-Truth Auditor, `Deep` Tier)

```markdown
Role: Ground-Truth Fact Auditor
Task: Independently read the target files and scripts (<paths>) plus referenced baselines/configs/logs.
Produce a strictly factual audit report covering:
1. Exact verification of every numeric claim, symbol name, path, and dependency cited;
2. Internal contradictions across files, versions, or specs;
3. Missing preconditions, unverified assumptions, or failing local checks.
Report ONLY directly observed file paths, lines, and command outputs. Do not propose stylistic rewrites.
```

---

## 5. Round 2+ — Delta Rebuttal & Convergence Prompt

```markdown
这是第 <R> 轮收敛辩论。P2 局部细节已封存进附录，**本轮严禁讨论 P2**。
只聚焦以下未决的 P0/P1 争议，并结合中立事实核查结果逐条交锋。

[中立事实核查补充（仅硬事实）]
<来自 research 子智能体或实测命令的客观路径/数据/结果>

[未决 P0/P1 争议台账]
| ID | 议题 | 上轮 Codex 核心质疑 | 我方本轮立场 (`ADOPT`/`REBUT`/`SYNTHESIZE`) 与证据 | 需要 Codex 本轮明确回应 |
|---|---|---|---|---|
| D1 | ... | ... | ... | 给出反例、撤回或升级为不可约权衡 |

[本轮交锋规则]
1. 不允许空泛赞同或重复上轮原话；已形成共识的条目只写“确认收敛”，不再展开。
2. 对我方 `REBUT` 项：若同意撤回，必须写明哪条新证据推翻了原假设；若坚持反对，必须给出具体反例或数据位置，指出我方推理漏洞。
3. 若某争议本质上是工程/学术取舍而非对错问题，标为 `IRREDUCIBLE_TRADEOFF` 并提炼给用户的二选一/三选一选项。

[输出格式]
对每条争议仅输出：`ID | 状态 (CONSENSUS / DISPUTED / IRREDUCIBLE_TRADEOFF) | 关键依据或反例 | 最终可落盘动作`
并在末尾给出 `CONVERGENCE_READY: YES / NO`（若为 NO，指出唯一仍卡住的 P0 ID）。
```
