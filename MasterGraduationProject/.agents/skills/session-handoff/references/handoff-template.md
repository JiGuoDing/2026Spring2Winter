# 记录契约与索引维护

一个项目一次提交一个对象或对象数组。草稿仅用于输入，后续索引完全由 Markdown 重建。全部新增字段均为可选，**完全向后兼容既有 v1 记录**。以下为虚构示例，替换全部内容。

~~~json
{
  "id": "search-20261216-compare",
  "task": "知识库检索",
  "title": "核对双路召回的关键证据",
  "event": "2026-12-16",
  "kind": "live",
  "status": "待复测",
  "summary": "样本回归通过，独立事件尚待验证。",
  "parents": [],
  "sources": ["依据 (1).md", "session:用户本轮确认按关键证据验收"],
  "roles": {
    "author": "codex",
    "executor": "gemini",
    "reviewer": "claude",
    "verification": "pytest + 人工抽检"
  },
  "artifacts": [
    {
      "path": "output/report.md",
      "role": "deliverable",
      "mutability": "mutable"
    },
    {
      "path": "archive/baseline.md",
      "role": "snapshot",
      "mutability": "immutable"
    }
  ],
  "open_items": [
    {
      "id": "EVAL-001",
      "summary": "独立事件集尚未回归验证",
      "status": "open",
      "blocking": true,
      "owner": "研发",
      "trigger": "上线评审前"
    }
  ],
  "resolved_items": [],
  "delta": "完成联调并保留旧基线。",
  "state": "目标为改善证据覆盖。保留原有权限过滤。对照结果见依据。独立验证尚未执行。",
  "next": "先整理未参与调参的事件，核对预期证据和权限。验收时报告每项证据是否出现及失败样本。"
}
~~~

## 必填字段

- `id` 在项目内唯一，`task` 是稳定可读的任务名称，二者各 1–64 个字母、数字、汉字、下划线或连字符，推荐短名称。`id` 取任务、事件、阶段组合，重试复用原值。
- `title`、`summary`、`status` 使用单行纯文本。`event` 为 `YYYY-MM-DD`、带 UTC 偏移的 ISO 时间或 `unknown`。不要用文件修改时间或补录时间猜测事件时间。`recorded` 为脚本生成的本地带时区时间。
- `kind` 取 `live`（当次）、`backfill`（补录）或 `revision`（修订）。`parents` 为同一任务的直接前序 `id` 数组，起点为空。修订列出被修订对象和现行前序。
- `sources` 至少一项。写项目根相对路径（用 `/`）、公开网址或 `session:` 开头的可核查会话描述。
- `delta` 包括本次新增和决定依据。`state` 摘要须自足，保留目标、当前有效选择、工作树和提交、关键路径、测试结果与未验证项、冻结边界。`next` 写按顺序的下一步、依赖、验收和权限。正文可用三级标题，引用统一放在 `sources`。

## 可选扩展字段（向后兼容）

- `historical`: 布尔值，明确不参与当前进度的旁支、后补旧史加 `true`。
- `session`: 单行会话来源、原交接时间或作者工具，勿写隐私。
- `roles`: 非空对象，键限 `author`、`executor`、`reviewer`、`verification`，均为单行纯文本，用于跨模型协作角色追踪。
- `artifacts`: 对象数组，用于把产出/快照与输入依据分开。每项必填 `path`（相对项目根）、`role`（`deliverable` / `snapshot` / `repro-script` / `report`）、`mutability`（`mutable` / `immutable`）；可选 `size`（非负整数）和 `sha256`（64 位十六进制）。登记时传入 `--fill-hashes` 可自动从磁盘补齐缺失的 `size` 和 `sha256`。
- `open_items`: 未决事项对象数组，每项必填 `id`、`summary`、`status`（`open` / `deferred` / `superseded`）、`blocking`（布尔值），可选 `owner`、`trigger`。
- `resolved_items`: 本轮关闭事项对象数组，每项必填 `id`、`resolution`、`evidence`。同一记录中 `open_items` 与 `resolved_items` 的 `id` 不得冲突。
- **继承规则**：新增记录时，直接有效前序中状态为 `open` 或 `deferred` 的 `open_items` 必须在新记录的 `open_items` 中延续或在 `resolved_items` 中显式关闭；漏项默认拦截（传 `--allow-drop` 时降级为警告）。既有历史记录在 `check` 中仅告警不追溯报错。
- 当所有有效末端都不含未决 `open_items` 时，派生索引与旧版逐字节一致；一旦存在未决项，索引自动在“任务概况”增加“未决”列并在文末追加“未决事项汇总”表。

## 归档迁移映射（`handoffs/migrations.json`）

移动已被历史记录引用的旧文件时，不改动历史记录，而是在 `handoffs/migrations.json` 中只追加对象数组条目：

~~~json
[
  {
    "from": "交付物/旧副本.docx",
    "to": "交付物/archive/旧副本.docx",
    "sha256": "<64位小写十六进制>",
    "moved_at": "2026-12-21",
    "by_record": "org-20261221-archive"
  }
]
~~~

校验器解析 `sources`、`artifacts` 与记录正文相对链接时，若原路径不存在，会自动沿 `from → to` 链查找新路径并检查循环。

## 分层校验与恢复

- `check`（默认，结构层）：核对字段契约、前序图、记录路径、本地路径存在性（含 `migrations.json` 解析）、正文链接、派生索引一致性及 `open_items` 承接。
- `check --evidence`（证据层）：在结构层基础上，校验全部 `immutable` 产物、最新有效末端 `mutable` 交付物以及 `migrations.json` 含 `sha256` 条目的大小与哈希。
- `check --portable`（可迁移层）：在结构层基础上，只读调用 Git（含 `-c core.quotepath=false`）检查活跃末端 `sources`/`artifacts` 是否已跟踪、是否被 `.gitignore` 忽略、是否有未提交脏改，并告警本机绝对路径与 `.tmp/` 引用。无 Git 时温和降级。
- `rebuild`：缺失或被手工改写的自动生成索引可重建（原件会留存 `.bak`）。`sources` 引用 `handoffs/README.md` 自身在重建期不会误报失败。
- 发布使用项目内短时目录锁、临时文件和同盘硬链接。在独立临时项目验证脚本可运行 `python -B scripts/test_handoff_index.py`。
