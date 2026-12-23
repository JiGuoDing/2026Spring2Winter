<!-- handoff-v1 {"artifacts":[{"mutability":"mutable","path":"thesis/ch1/第一章_改后初稿_第六版.md","role":"deliverable","sha256":"ec0f9818cd37a3f88ed443213d5c7d41bd1b76facd86da53004cdc000b058a7c","size":86857},{"mutability":"immutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/before-workload-refactor-and-extval.zip","role":"snapshot","sha256":"df535c76c20e2ba898ca45664776378137ef07a089e63da0d23ae900fd6a9038","size":4647332},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt","role":"report","sha256":"14d7f79f12ceb3726abf6d05e2e5861fb370f7bd7ac8f276e013f845ec148075","size":6819},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/check_chapter.py","role":"repro-script","sha256":"a4d5626ee2a4e81b884c43c87e56563c150a39bf42c410bf86d81a86b2ccc7e7","size":4837},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_data.py","role":"repro-script","sha256":"322ac87c11004206a6850e09e2a234f130e0ee61fc65082575110883465cc711","size":10483},{"mutability":"mutable","path":"design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py","role":"repro-script","sha256":"eb51297755ceb74e96321b44708e8120ad428352a5a9c5d02bba2187aea6077b","size":13561},{"mutability":"mutable","path":"thesis/ch1/figures/v6-revised/chart-data.json","role":"deliverable","sha256":"a0849d1676b8a0aca8064f4b7c88feda9cd8c556873ff01b4ddd1c820234b6db","size":17492},{"mutability":"immutable","path":"experiments/public_ext_val/bird/eval_bird.py","role":"repro-script","sha256":"0635bbada6694498713412eb79c19b0fd1fefb905a7e81bc283f83718a349555","size":43389},{"mutability":"immutable","path":"experiments/public_ext_val/bird/eval_report.json","role":"report","sha256":"949f4cb36a29f06ee9e5d9c5c57abe7a027e870b2b6be7a865c6be3e855e80ef","size":94939},{"mutability":"immutable","path":"experiments/public_ext_val/bird/eval_sensitivity.py","role":"repro-script","sha256":"9b8e8d8982ad5be3c0719d1c3d76307d7c02e6137a8c69d59f12cdf41f0ef122","size":4714},{"mutability":"immutable","path":"experiments/public_ext_val/bird/eval_sensitivity.json","role":"report","sha256":"3a66356d0843fcd66bab7bc70498e1c6104266b3c41cc7d772779db0f7eb1d62","size":3542},{"mutability":"immutable","path":"experiments/public_ext_val/traces/probe_report.json","role":"report","sha256":"9e330af16e971bfa9a7db506bd9576d3f930594cdcef2b04050dbada2d9fb1a4","size":6648}],"event":"2026-12-23","id":"ch1-workload-refactor-bird-extval-20261223","kind":"revision","open_items":[{"blocking":false,"id":"ch1-v6-citations","status":"deferred","summary":"第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。","trigger":"全论文合稿阶段"},{"blocking":false,"id":"ch1-v6-layout","status":"deferred","summary":"尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。","trigger":"学位论文套模板终排"},{"blocking":false,"id":"ch1-v6-archive-hashes","status":"open","summary":"旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。"}],"parents":["ch1-claim-figures-race-20261222"],"recorded":"2026-12-23T11:19:20+08:00","resolved_items":[],"roles":{"author":"user + antigravity","executor":"antigravity","reviewer":"codex (read-only ephemeral)","verification":"check_chapter.py (3 PASS, 55 sealed) + nature-figure QA (8/8 0 fail/0 warn) + Codex read-only BIRD & Ch1 checks"},"sources":["design/research/第一章_工作负载重构与公开数据外部验证计划_2026-12-23.md","experiments/public_ext_val/bird/probe_report.json","experiments/public_ext_val/bird/eval_report.json","experiments/public_ext_val/bird/eval_sensitivity.json","experiments/public_ext_val/traces/probe_report.json","session:作者批准方案 B 与新命名（标准表达请求负载/标准表达、多样化表达请求负载/多样表达），确认 Mooncake/Azure 探针 NO-GO，并明确更正第二章定位为偏学术科研的硕士学位论文研究章节而非工程实现"],"status":"方案 B 全部完成并通过全部门禁（55 项封存），待作者决定是否转入第二章学术研究","summary":"按方案 B 将双组负载统一更名为标准表达/多样表达、重组 1.4.1 为三层结构、重绘 fig1-4..6，并在 1.4.2 末嵌入经 Codex 只读审计的 BIRD dev 公开数据库问答补充验证（表 1-4，含集合口径敏感性），同时归档 Mooncake/Azure NO-GO 探针并更正第二章学术科研定位。","task":"第一章研究路线","title":"完成工作负载重命名、1.4.1 三层重组与 BIRD 外部验证嵌入"} -->
# 完成工作负载重命名、1.4.1 三层重组与 BIRD 外部验证嵌入

**第一章研究路线** · 方案 B 全部完成并通过全部门禁（55 项封存），待作者决定是否转入第二章学术研究 · 修订 · [返回索引](../../README.md)

事件 2026-12-23　记录 2026-12-23T11:19:20+08:00

按方案 B 将双组负载统一更名为标准表达/多样表达、重组 1.4.1 为三层结构、重绘 fig1-4..6，并在 1.4.2 末嵌入经 Codex 只读审计的 BIRD dev 公开数据库问答补充验证（表 1-4，含集合口径敏感性），同时归档 Mooncake/Azure NO-GO 探针并更正第二章学术科研定位。

前序　[完成一图一Claim极简重绘与双引擎多Skill盲评选优](2026-12-22_第一章研究路线_完成一图一Claim极简重绘与双引擎多Skill_ch1-claim-figures-race-20261222.md)

角色　author: user + antigravity · executor: antigravity · reviewer: codex (read-only ephemeral) · verification: check_chapter.py (3 PASS, 55 sealed) + nature-figure QA (8/8 0 fail/0 warn) + Codex read-only BIRD & Ch1 checks

## 本次增量

执行并完成作者批准的方案 B（修订前已封存 `before-workload-refactor-and-extval.zip`，36 文件，`4,647,332 B`）：

1. **定位更正**：明确第二章是硕士学位论文的**学术科研章节**（围绕研究问题、形式化建模、方法设计与实证验证展开），而非“Flink Agents 工程实现”。
2. **工作负载重命名与第 1.4.1 节三层重组**：正文、表 1-3 与表 1-5 至表 1-7、`plot_data.py`、`plot_charts.py`、`实验设计.md`、`README.md` 与图 1-4 至图 1-6（含图 1-5 横轴标签“请求负载”）统一替换为**标准表达请求负载（简称标准表达）/ 多样化表达请求负载（简称多样表达）**（底层归档键 `original` / `independent` 不变）。全部 7 张原主数据表数值零改动。第 1.4.1 节按课题组硕士论文实验体例重组为“（1）业务环境与受控基准构造 →（2）请求负载与更新负载 →（3）执行方式、实测代价与超参数设置”。
3. **BIRD dev 公开数据库问答补充验证（嵌入第 1.4.2 节末，新增表 1-4）**：完整 BIRD dev（1,534 题，11 个真实 SQLite 库，`Xenova/bge-small-en-v1.5` 编码），按 `db_id` 划分 4 个开发库（533 题）和 7 个留出评价库（1,001 题）。冻结英文规则后在留出七库执行 20 种子顺序 Top-1 检索（主阈值 0.85，平均原始候选 164.00 条、可判定 158.00 条），通过可执行在线决策不变性测试（4,323 次判定零失配）。原表 1-4–1-8 顺延为表 1-5–1-9。
4. **Codex 双轮只读审计与修正**：首轮审计 BIRD 脚本/报告未发现直接在线标签泄露，并要求收紧六项限定（已全部写入正文与表 1-4：在线决策不变性测试边界、多重集合与去重集合口径下 `sim_param_schema` 对开发集冻结阈值对照的 `W/A` 排名反转 `79.41% vs 84.62%` → `79.41% vs 76.92%`、0.88 次级阈值不占优、跨排列仅放行 3 对不同匹配候选含 1 对完全重复问句、`formula_1` 完赛/未完赛干净案例 11 对 9、命名实体与 schema 合并启用的归因边界），并沉淀 `eval_sensitivity.json`。终稿只读复核无 BLOCKER，已修正 1 项 MAJOR（“18 个受控更新事件与 640 次真实后端执行”）及 3 项 MINOR（表 1-7 显式引述、缓和“稳健改善/显著过滤”、更名“开发集放行率匹配对照”）。
5. **Mooncake / Azure 探针 NO-GO 归档**：`experiments/public_ext_val/traces/probe_report.json` 证实缺失 4 个必需状态字段、`query_emb` 全空且时间统计特征严重偏离（Mooncake 94.56% 零秒间隔、Azure 近泊松 `CV=1.009`），按计划硬性停止条件归档不接入正文。

## 截至本阶段的任务状态

第一章第六版已完成方案 B 全部内容并通过全套验收：

- **主稿与结构**：`thesis/ch1/第一章_改后初稿_第六版.md` 含 19 个标题、8 张图、9 张表（表 1-2 符号表、表 1-4 BIRD 补充表、其余 7 张原主数据表数值零改动）、11 个行间公式、4 个定义、3 段算法、12 条脚注；零旧称与套话残留，全部编辑文件为纯 UTF-8/LF。
- **图件与校验**：重绘后的 `fig1-4..6`（SVG/PDF/PNG）与 `chart-data.json` 已安装至 `thesis/ch1/figures/v6-revised/`。QA：`audit_pdf_text` 8/8 PASS、`audit_figure_collisions` 8/8 LITERAL 0 fail / 0 warn、`audit_panel_alignment` 2/2 0 fail / 0 warn。`check_chapter.py` 退出码 `0` 且三条 PASS 全通过（`SHA256SUMS.txt` 共 55 项封存，较前次 50 项更新 17 项、新增 5 项，冻结文件零改动）。
- **未改动冻结边界**：`dataset/`（含六个 `v0.3.0` 核心文件）、`exp_motivation/`、`sim/results/result_key_v2_20261221/`、`docs/operations/`、`verify_results.py`、历史 `.zip` 快照及并行会话文件均未修改。大体积 BIRD SQLite 库与 ONNX 模型保留于工作区外缓存目录，未入仓。
- **工作树状态**：本轮改动均未执行 `git commit` 或 `git push`。
- **外部验证核心边界**：BIRD 仅验证静态快照下“语义相似不足以保障复用安全、结构化参数核验可过滤大部分冲突但存在覆盖与误拒绝权衡”，不涉及反馈闭环、暴露预算、动态失效与容量调度；不宣称无条件安全复用或端到端零泄露。
- **第二章定位提醒**：第二章为学术科研章节（非工程实现）。

## 下一步与验收

1. 如需提交版本库，先由作者确认是否对当前未提交的第一章成果与 `experiments/public_ext_val/` 隔离目录执行提交（绝不纳入工作区外缓存目录）。
2. 后续可直接推进**第二章学术科研工作**（先梳理第二章研究问题、已有工作缺口、形式化建模与实验设计方案），避免使用工程实现口径。
3. 全论文合稿阶段统一处理 `ch1-v6-citations`（1.0 节文献核验与编号）与 `ch1-v6-layout`（学校模板套排）。

## 依据

- [第一章_工作负载重构与公开数据外部验证计划_2026-12-23.md](../../../design/research/第一章_工作负载重构与公开数据外部验证计划_2026-12-23.md)
- [probe_report.json](../../../experiments/public_ext_val/bird/probe_report.json)
- [eval_report.json](../../../experiments/public_ext_val/bird/eval_report.json)
- [eval_sensitivity.json](../../../experiments/public_ext_val/bird/eval_sensitivity.json)
- [probe_report.json](../../../experiments/public_ext_val/traces/probe_report.json)
- 会话证据　作者批准方案 B 与新命名（标准表达请求负载/标准表达、多样化表达请求负载/多样表达），确认 Mooncake/Azure 探针 NO-GO，并明确更正第二章定位为偏学术科研的硕士学位论文研究章节而非工程实现

## 产出与快照

| 路径 | 角色 | 可变性 | 大小 | SHA256 |
|---|---|---|---|---|
| [第一章_改后初稿_第六版.md](../../../thesis/ch1/第一章_改后初稿_第六版.md) | deliverable | mutable | 86857 | ec0f9818cd37 |
| [before-workload-refactor-and-extval.zip](../../../design/research/第一章第六版_导师意见修订_2026-12-22/before-workload-refactor-and-extval.zip) | snapshot | immutable | 4647332 | df535c76c20e |
| [SHA256SUMS.txt](../../../design/research/第一章第六版_导师意见修订_2026-12-22/SHA256SUMS.txt) | report | mutable | 6819 | 14d7f79f12ce |
| [check_chapter.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/check_chapter.py) | repro-script | mutable | 4837 | a4d5626ee2a4 |
| [plot_data.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_data.py) | repro-script | mutable | 10483 | 322ac87c1100 |
| [plot_charts.py](../../../design/research/第一章第六版_导师意见修订_2026-12-22/plot_charts.py) | repro-script | mutable | 13561 | eb51297755ce |
| [chart-data.json](../../../thesis/ch1/figures/v6-revised/chart-data.json) | deliverable | mutable | 17492 | a0849d1676b8 |
| [eval_bird.py](../../../experiments/public_ext_val/bird/eval_bird.py) | repro-script | immutable | 43389 | 0635bbada669 |
| [eval_report.json](../../../experiments/public_ext_val/bird/eval_report.json) | report | immutable | 94939 | 949f4cb36a29 |
| [eval_sensitivity.py](../../../experiments/public_ext_val/bird/eval_sensitivity.py) | repro-script | immutable | 4714 | 9b8e8d8982ad |
| [eval_sensitivity.json](../../../experiments/public_ext_val/bird/eval_sensitivity.json) | report | immutable | 3542 | 3a66356d0843 |
| [probe_report.json](../../../experiments/public_ext_val/traces/probe_report.json) | report | immutable | 6648 | 9e330af16e97 |

## 未决与已关闭事项

### 未决事项

- `ch1-v6-citations` [deferred · 非阻塞] 第 1.0 节仍为绪论素材，引用沿用已有编号，待全论文整合时核对外部文献与编号。（触发：全论文合稿阶段）
- `ch1-v6-layout` [deferred · 非阻塞] 尚未按学校模板终排，需核对公式、表宽、图号、图中文字和分页。（触发：学位论文套模板终排）
- `ch1-v6-archive-hashes` [open · 非阻塞] 旧交接 chapter-v6-20261221 锁定两份后被更新的同路径材料，默认全库证据检查报错。旧字节已由第 1.1 节改写前快照逐项核实。
