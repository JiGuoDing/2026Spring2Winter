---
name: session-handoff
description: 按任务和里程碑创建可接续的增量 Markdown 交接，维护项目时间线、任务索引、未决事项继承与证据校验。用于用户要求交接、沉淀推进过程、整理历史、压缩上下文以便跨会话或换机继续时。只读恢复请用 session-resume。
---

# 增量交接

一次调用可产生多份记录。目标是让新接手者读某项任务的一份最新记录就能继续，沿前序能解释当时为什么做出选择。使用会话语言，保留原术语和决定性原话。不要自动安装钩子或监控所有工作区改动。

## 确认项目和任务

1. 用户指定的目标优先。结合工作目录、项目 README、AGENTS 和目标文件定位实际项目根。多项目仓库分别处理，不把 Git 根目录或技能所在目录直接当作交接根。默认使用项目内的 `handoffs/README.md` 和 `handoffs/records/`。遇到同名人工文档先保留并说明。明确指定单独导出文件时按要求导出，未经授权不替换旧文件。
2. 先读索引与目标任务的最新记录。索引缺失或过期就交叉检查记录目录。没有增量记录时，以项目约定的旧交接文件（例如 `SESSION_HANDOFF.md`）为背景，不覆盖它。仅在用户要求历史整理时批量查阅归档。遵守项目要求的必读文件。
3. 以本会话用户指令和已核实的实际工作为准。Git 状态、其他会话的文件、转发通知和自动检查可提供线索，不能单独决定归属。不要把无关任务写成已完成事项、待办或后续提示。不得写入凭据、个人隐私、内部推理或原始对话全文。

## 只记录新增的实质变化

- 先按独立目标划分任务，再按重要决策、可验证成果、方向转折或明确阻塞拆分阶段。一个阶段一份。一般讨论并入相关里程碑，重复调用且无变化时返回现有入口。相同事件的多个来源尽量合并。
- 复用任务名和已有记录标识。对照上次摘要与证据，避免改写同一结论后重复登记。同一任务的后续记录指向有效前序。独立任务用来源互引。存在多个分叉时保留双方，明确选定后再继续，需要合并时列出所有相关前序与解决依据。
- 更正或推翻结论时新增修订，写明变化、原因、影响和被修订的记录。旧记录不动。补录要区分事件时间、原始文档时间和实际整理时间。历史插入不应把已确认的新状态顶掉。无法确认时间的材料标记 unknown。
- 每份都写清新增内容和截至该阶段的任务摘要。区分已确认、建议、假设、被替代、已否决、未知。说明原因、替代方案、失败及证据限制。关键缺口写 TBD 及核验办法。只保留有助接续的上下文，避免复制整条历史。
- **未决事项继承**：优先使用可选结构化字段 `open_items`（`open` / `deferred` / `superseded`）和 `resolved_items` 记录跨里程碑未关闭事项与显式关闭依据，防止长链条迭代中静默丢失。前序未关闭的 `open_items` 必须承接或明确关闭（确实需要移除时显式传 `--allow-drop`）。
- **依据与产出分离**：`sources` 放输入依据、决议文档与 `session:` 说明；可选 `artifacts` 放本轮核心交付物、只读快照、可复现脚本与报告，标明 `role` 与 `mutability`（`mutable` / `immutable`），建议登记时加 `--fill-hashes` 记录 `size`/`sha256`。跨模型接力时建议填写可选 `roles`（`author` / `executor` / `reviewer` / `verification`）。
- **归档迁移不改旧记录**：移动已被历史记录引用的旧附件时，先在 `handoffs/migrations.json` 追加 `from` → `to` 映射与 `sha256`，不得修改已登记的历史记录。

## 落盘和分层复核

按[记录契约和示例](references/handoff-template.md)在项目外准备 UTF-8 JSON 草稿。使用技能目录内的 [Python 脚本](scripts/handoff_index.py)（Python 3.10+，仅标准库），传入明确的项目根。下列路径以当前技能目录为起点。

~~~text
python -B scripts/handoff_index.py preview --root PROJECT --input DRAFT.json [--fill-hashes] [--allow-drop]
python -B scripts/handoff_index.py add --root PROJECT --input DRAFT.json [--fill-hashes] [--allow-drop]
python -B scripts/handoff_index.py check --root PROJECT [--evidence] [--portable]
~~~

先核对预览中任务、文件与未决事项承接结果，再登记。失败后先查看已发布的记录，使用相同标识与内容重试，勿重复创建。脚本新增记录并派生导航索引，不手写索引。需要修复时见[记录契约](references/handoff-template.md)。没有 Python 时仍可阅读既有 Markdown，可交付待登记的增量草稿并标明未入索引。

- 默认 `check` 查结构、前序图、本地路径（含 `migrations.json` 解析）、正文链接、派生索引摘要与 `open_items` 承接。
- 里程碑交付前或跨模型复核时加 `--evidence`，校验 `immutable` 产物、最新有效末端 `mutable` 交付物及 `migrations.json` 的 `size`/`sha256`。
- 换机或准备提交 Git 前加 `--portable`，检查活跃末端 `sources`/`artifacts` 是否已入 Git、是否被 `.gitignore` 忽略、是否有未提交修改，以及正文是否引用本机绝对路径或 `.tmp/` 目录。

核对时间线和任务线能打开同一份文件、原记录未改、每个实质主题都有去向。核实引用和工作区状态，包括未提交成果、已运行和未运行的验收。历史机器状态不代表当前事实。新任务应给出第一步、依赖和验收条件，存在权限门槛时写清。交付索引、新增或跳过数量、直接入口、主要待确认事项和冲突。提供可复制的 `$session-resume 任务名或记录路径` 提示。
