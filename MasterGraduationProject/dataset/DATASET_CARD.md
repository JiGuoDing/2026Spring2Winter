# 数据集卡片：流式智能体缓存实验数据系统 v0.9.0

> 完整说明（数据模型、构造方法、已完成实验与结果、未完成实验清单）见 **`REPORT.md`**。
> 本卡片只给摘要与边界。`v0.9.0` 延续冻结 `v0.3.0` 主干数据与四部署 / 三模型家族（`Gemma-4-26B-A4B`、`gpt-oss-20b`、`Qwen3.8-27B`）全套实测对照，进一步新增 **20,000 篇 / 100,170 块生产级 RAG 扩容语料与 6 阶段实测基准**（含 RTX 3090 FP16 与 CPU ONNX）、**444.5 万行双平台只读 ACT 网关压测**、**`plan` 槽位绑定本地实测**，以及基于 **FAST'25 Mooncake 与 OSDI'24 Azure 真实生产轨迹嫁接的 3,000 请求评估流**（`verify.py --all` **62 / 62 PASS**）。

## 一、这是什么

一个面向"缓存价值建模与生命周期控制"的可复现实验数据系统，覆盖智能取数场景下的四类缓存对象
（`resp` / `rag` / `act` / `plan`）、三类证据（文本知识、语义层口径、血缘边）、五类失效事件，
以及"同题不同问法"的语义簇结构。

**这不是**真实企业数据平台的镜像，也**不包含**真实用户请求或真实业务文档。除明确标注为
`measured` 的项之外，所有内容由本仓库脚本按固定种子确定性构造。v0.2.0 的构造改动依据是
`dataset/audit_v010_report.json`（体检报告），不是主观判断。

## 二、规模（实测值）

| 组件 | 规模 | 说明 |
|---|---|---|
| 取数库 | 60 表 / 49,040 行（v0、v1）；62 表 / 49,560 行（v2） | v2 新增 2 表并给 3 表加列，模拟结构变更 |
| 快照 | 3 份（v0/v1/v2） | 生效时刻 00:00 / 06:00 / 12:00（UTC） |
| 知识文档 | 核心 2,000 篇 × 3 版本 = 6,000 行（13,770 块）；`scale/` 扩容至 **20,000 篇 / 100,170 块**（单快照 90,910 活跃块，20.16×） | 核心：字段卡 1,200 / 白皮书 200 / 指标卡 150 / 工具卡 100 / 计划卡 60 / 专题 290；`scale/` 含 18,000 篇同域干扰文档 |
| 版本变更记录 | 1,360 条 | 修改文本、修改数字、新增块、删除块 |
| 题库 | 200 题 / 600 条主张 / 40 个语义簇 | 单表 60 / join 70 / 嵌套 70；主张数 1–5 条不等 |
| 血缘图 | 84 条边 | 含三跳链 `dim_customer → fact_orders → fact_sales_daily → agg_daily_sales` |
| 请求流 | 3,000 主基准；5 个种子副本各 3,000；2 条长流各 5,000；**2 条真实追踪嫁接流各 3,000**（Mooncake FAST'25 / Azure OSDI'24） | 18 小时；Mooncake 突发 `CV=4.17` / `Gini=0.587`，Azure `Gini=0.688` / `Top20%=73.8%` |
| 更新事件 | 40 条（schema 14 / metric 8 / lineage 6 / data row 6 / codebook 6） | 6 条 codebook 为无关更新负对照；30 条命中答案主张 |
| 工具与计划池 | 100 act + 60 plan | `downstream_tools` 非空 80%，五档梯度 20/20/7/4/49 |
| 成本剖面 | 6 路径 + 3 对照阶段 + 三模型 + `plan` 槽位绑定，238 数据行（236 实测或回填 / 2 待回填） | 本地阶段实测 + 三模型 300 条真机标定 + `plan` 槽位绑定 P50 0.0143 ms；仅 `api-large-placeholder` 2 行 pending |
| 安全复用标签 | 300 条（150 安全 / 150 负例）＋10 条双视角分歧 | 负例 N1 30、N2 30、N3 35、N4 30、N6 25；N5 无副作用场景 |
| 分支配对 | 120 对 | 本地部分实测，模型部分留空 |
| 句向量 | 600 × 512 float32，L2 归一化 | 真实 ONNX 推理（bge-small-zh-v1.5），非 TF-IDF 代理 |

**更新影响面（C3 实验口径）**：文档级受影响请求 1,795 条（去重）、主张级 874 条（去重）、
(更新, 请求) 受影响对 1,102 个；其中 **ρ<0.5（局部修复）占 73%**，大改占 27%。

## 三、双时间戳与版本语义

v0.2.0 起，文档版本有两个时刻，**不能混用**：

| 字段 | 含义 | 用途 |
|---|---|---|
| `docs_versioned.updated_at` / `update_events.effective_at` | 新版本在底层**生效**的时刻 | 判定"真值上是否已过期" |
| `update_events.timestamp` | 系统**收到通知**的时刻 | 判定"系统当时知道什么" |
| `update_events.notification_delay_s` | 两者之差，实测 0.03–3.0 小时（中位 1.6） | 通知延迟统计 |

由此产生两个标签视角：

- `safe`（真值视角）：证据版本在两次请求之间按 `effective_at` 是否变化。
- `safe_system`（系统视角）：按 `notified_at` 是否变化。规则：若某版本由更新事件引入，`notified_at`
  取事件 `timestamp`；否则取 `updated_at`。

恒有 `safe_system ⇒ safe`。反方向（真值过期但系统不知情）在本数据中**结构上为 0**：2,000 篇文档在
06:00/12:00 批量升版且即时通知，跨版本的请求对必然让系统同时看到变化。因此可观测的分歧只有
10 条"系统保守误失效"（`safe=True, safe_system=False`）：条目事实上仍正确，系统因刚收到通知而误判过期。
这是可测量的管理成本，不是数据缺陷。

## 四、构造与实测的边界

| 数据项 | 构造（constructed） | 实测（measured） |
|---|---|---|
| 库表结构与数据行 | 100% | — |
| 知识文档正文 | 100% | — |
| 题面、gold SQL、语义簇 | 100% | — |
| 题目答案值 | — | 100% 由 gold SQL 执行得出 |
| 请求到达、租户、改写 | 100% | — |
| `t_act_ms`（校准模板） | — | 100% 实测 |
| 成本表本地阶段 | — | 实测 |
| 成本表模型阶段 | 2（`api-large-placeholder` 待回填） | 三模型 300 条真机标定 + `c=1/8/16` 并发实测：`Gemma-4` 均值 7.25 s、`gpt-oss-20b` 19.29 s、`Qwen3.8-27B` 119.45 s |
| 句向量 | — | 实测（模型推理，同批序逐字节可复现） |
| 安全复用标签 | 规则谓词判定（可程序复现） | 人工复核清单 60 条，复核未做 |

**判据**：`measured` 列非空即实测；留空并标 `pending` 即未测。任何估算值都不得写入 `measured`。

**测量效度**：纯内存检查在微秒量级是物理事实，不是空计时。成本表给出"每条请求实际遍历的对象数"
与 `check_full`（36.6 µs）、`locate_full_scan`（63.1 µs）两个上限对照；换算到毫秒的杠杆见 `costs/README.md` §6。

## 五、真值定义

1. **数值层**：`gold_sql` 在指定快照上的执行结果，规范化后比对（列序无关、行序无关、浮点 6 位）。
2. **口径层**：指标卡证据，指向 `metric_XXX` 的具体块与版本。
3. **主张层**：每题 1–5 条事实表述，每条挂 1–2 个证据块；块 ID 跨版本稳定，内容变则 hash 变。
4. **安全复用**：五条件同时成立——同题 ∧ 答案仍正确 ∧ 证据块版本相容 ∧ 权限域相容 ∧ 时间窗覆盖；
   并且区分真值视角与系统视角（见第三节）。

## 六、时间线与复现

| 时刻（UTC） | 事件 |
|---|---|
| 00:00 | 快照 v0、文档版本 1 生效 |
| 06:00 | 快照 v1、文档版本 2 生效 |
| 12:00 | 快照 v2、文档版本 3 生效 |
| 00:00–18:00 | 请求流跨度；请求的 `snapshot.index` 不得晚于到达时刻 |

```bash
python dataset/tools/audit_v010.py          # 体检
python dataset/db/build.py                  # 三份快照
python dataset/knowledge/build.py            # 知识层
python dataset/tasks/build.py                # 题库（600 主张、40 簇）
python dataset/events/build.py               # 事件层（双时间戳）
python dataset/costs/runner.py               # 成本剖面
python dataset/labels/build.py               # 双视角标签
python dataset/tools/build_embeddings.py     # 句向量
python dataset/verify/verify.py --all        # 62 项断言
python dataset/tools/gen_manifest.py
```

固定种子 42（主）与 42–46（流副本）。同参数重跑，各生成文件哈希一致（`branch_pairs` 含实测计时除外）。

## 七、许可与可获取性

- 本数据集**未使用任何第三方数据集**，无外部许可证约束。
- 建议对数据本体采用 CC BY 4.0、对生成脚本采用 MIT，并在论文附录给出版本号与哈希。
- 句向量依赖的模型权重（`Xenova/bge-small-zh-v1.5`，Apache-2.0）缓存在 `embeddings/cache/`，可删可重下，不计入 MANIFEST。
- 数据不含真实个人信息；文档与请求均为合成文本。

## 八、已知局限

1. **核心与扩容分层**：6 个 `v0.3.0` 冻结核心文件仍保持 60 表 / 5 万行与 2,000 篇核心文档；生产级延迟与并发特征通过外挂扩容资产刻画（`scale/` 20,000 篇 / 100,170 块 RAG、`prod_scale.sqlite` 444.5 万行只读 ACT 网关、`streams/trace_mooncake_3000.jsonl` 与 `trace_azure_3000.jsonl` 嫁接流），二者在实验报告中分栏区分。
2. **无副作用工具**：`act` 全只读，工作流为单轮固定拓扑 Plan-and-Execute；多轮 ReAct 循环与带副作用写操作明确属于本文范围外。
3. **人工复核待完成**：300 条安全复用标签由双视角规则谓词确定性生成，60 条分层复核清单（`labels/to_review.csv`）待作者完成人工复核并报告一致率。
4. **单合成业务域**：数据源自销售 / 供应链 / 财务 / 运营的合成指标取数域，跨域迁移与开放域真实文本分布未验证。
5. **无 `(F,T)` 静默过期窗口**：如第三节所述，由于批量升版即时通知，`(F,T)` 在本数据中结构上为 0；可观测分歧为 10 条 `(T,F)` 系统保守误失效。
6. **主更新流规模边界**：主基准 `update_events.jsonl` 含 40 条更新事件（6 条负对照 + 34 条有效命中；主张级去重 874 请求、1,102 对、文档级去重 1,795 请求）与 3 个快照（`v0/v1/v2`），用于短窗稀疏更新基准评测；长周期高突发更新测试需通过独立外挂流扩展。
7. **工具失败重试假设边界**：`costs/tool_cost_model.json` 中的远程失败率与重试参数标注为 `assumed`，不得作为真机实测引用；生产并发排队统一以 `act_prod_costs.csv`、`rag_rerank_scale_*` 与 `model_concurrency_costs.csv` 真机实测为准。

## 九、版本与哈希

- 版本：`dataset-v0.9.0`（2026-12-02，2026-12-07 卡片口径统一）
- 契约变更：`contracts/CHANGELOG.md` 的 `v0.9.0` 条目（新增 100k 生产级 RAG CPU/RTX 3090 实测、Mooncake/Azure 嫁接流、444.5 万行双平台 ACT 压测、`gpt-oss-20b` 第三模型家族全套 5 套件标定、`plan` 参数化模板本地槽位绑定实测、62 项断言全绿）+ `v0.8.0`–`v0.2.0` 条目
- 变更依据：`audit_v010_report.json` 及 `docs/数据集v0.9.0完善与实验架构探讨总结_2026-12-02.md`
- 各文件哈希见 `MANIFEST.json` 与各子目录 `MANIFEST.json`

### 补充：思考量（20 条，辅助口径）

- `qwen3.8-27b` 思考占 completion token 的 **p50 87% / p95 92%**；思考字数与 resp 时长 Spearman ρ=0.988。
- 这 20 条用独立进度文件（`requests_progress_supp.jsonl`）测量，不计入 300 条主标定；主标定的 `completion_tokens` 已包含思考 token。

## 十、追加真机实测与 `v1_long` 长程扩展集（2026-12-07 ~ 12-08）

> 以下资产均为**零破坏追加**，6 个 `v0.3.0` 冻结核心文件未作任何改动，`verify.py --all` 保持 **62/62 PASS**。

1. **三模型 SQL 注入版 `repair_v2` 与 `c=4` 并发标定（`costs/repair_v2/`）**：
   - 测量脚本 `costs/measure_repair_v2_sql_injected.py`（单测 `costs/tests/test_measure_repair_v2.py` 全绿），已通过 `--writeback` 非破坏性追加写入 `costs/path_costs.csv` 与 `costs/model_concurrency_costs.csv`。
   - 覆盖 `Gemma-4-26B-A4B`、`gpt-oss-20b`、`Qwen3.8-27B` 三模型在更新后真实 SQLite 数值注入条件下的 `DualVerify` 通过率、金标准确率与 `ρ<0.5` 净省时，以及留出 `c=4` 实测并发曲线。
2. **追加式 7 天长程扩展集（`v1_long/`）**：
   - 构建与校验脚本：`v1_long/build_v1_long.py`、`v1_long/verify_v1_long.py`（**5 项硬不变量 PASS**，26/26 文件 SHA-256 锁定于 `v1_long/MANIFEST.json`）。
   - 规模：200 题 × 12 风格（8 常见 + 4 未见）= **2,400 条同义改写** + 真实 ONNX `(2400, 512)` 句向量；8 个渐进 SQLite 快照（`s0..s7`，1,600/1,600 真实 `gold_sql` 真值哈希）；`docs_v1_long.jsonl`（7,137 行，467 份文档 `v1..v12` 版本链）；18 个共享 RAG Bundle 与纯在线 BM25 索引；4 条独立 7 天长程流（`v1_val` + `v1_test_1..3`，每条 15,000 请求 / 200 更新，覆盖 `etl_prepeak_burst`、`hotspot_storm_mixed`、`steady_uniform`、`cold_antihot`、`placebo_codebook` 五类场景），严格隔离顶层 `online_visible` 与嵌套 `eval_only`。
