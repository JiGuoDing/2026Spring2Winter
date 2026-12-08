# MasterGraduationProject 目录索引

本目录用于统筹硕士学位论文的正文撰写、系统方案设计、数据集构建、动机实验、离散事件仿真、文献调研与工程运维记录。当前已按「正文交付 / 方案设计 / 数据集 / 动机实验 / 离散事件仿真 / 文献 / 工程与交接文档」七大板块完成分层。

> [!IMPORTANT]
> **`dataset/` 与 `exp_motivation/` 须保持原位且不可改名**：`exp_motivation/scripts/` 与 `sim/` 通过相对路径强依赖同级目录，`.gitignore` 与 6 个 `v0.3.0` 冻结核心文件的 SHA-256 校验也绑定了具体文件路径。

---

## 核心入口速查（新会话接手请从前两项读起）

| 用途 | 入口路径 | 说明 |
|---|---|---|
| **最新跨机交接指南** | [docs/毕设交接_2026-12-08.md](docs/毕设交接_2026-12-08.md) | **新电脑 / 新 Agent 会话第一必读**：权威现状、6 条硬红线、迁移体检命令与下一步路线 |
| **12-07~08 实验全记录** | [docs/毕设开发与实验全过程记录_2026-12-07_to_2026-12-08.md](docs/毕设开发与实验全过程记录_2026-12-07_to_2026-12-08.md) | Stage 1B 真机三模型实测、`v1_long` 扩充、Codex 审计修坑与 210 组盲测全表 |
| **论文当前主稿** | [thesis/ch1/第一章_改后初稿_第三版.md](thesis/ch1/第一章_改后初稿_第三版.md) | 第一章最新改稿（写于 12-04，待同步 12-08 `v1_long` 与 Stage 1B 实测结果升级第四版） |
| **第一章现行设计索引** | [design/current/README.md](design/current/README.md) | 仅保留 12-07/12-08 权威主线文档；12-07 前旧稿已无损归档至 `design/archive/ch1_pre_1207/` |
| **第二章系统规格** | [design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md](design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md) | 已从第一章剥离的 Flink Agents 路径承诺缓存实现章节规格 |
| **仿真与盲测结果** | [sim/results/v1_long_v11/summary_report.json](sim/results/v1_long_v11/summary_report.json) · [summary_tables.csv](sim/results/v1_long_v11/summary_tables.csv) | 最新 v1.1 版 C1–C4（232 组盲测 + 600 更新窗口分层 Bootstrap + 反作弊安慰剂） |
| **数据集总入口** | [dataset/DATASET_CARD.md](dataset/DATASET_CARD.md) · [dataset/v1_long_v11/MANIFEST.json](dataset/v1_long_v11/MANIFEST.json) | 冻结底座 `v0.9.0`（62/62 PASS）+ 最新主扩展集 `v1_long_v11`（5 项硬不变量 PASS；大体积生成内容不入库，可用构建脚本重建） |
| **动机实验汇总** | [exp_motivation/RESULTS.md](exp_motivation/RESULTS.md) | M0–M3 动机实验结果总览与图表索引 |
| **GPU 服务运维** | [docs/gpu02推理服务使用说明.md](docs/gpu02推理服务使用说明.md) | `gpu02` 推理服务部署、启停与调用说明（当前已停服清卡） |
| **协作与写作规范** | [AGENTS.md](AGENTS.md) | 科研写作风格、证据约束与协作成员约定 |

---

## 目录结构总览

```text
MasterGraduationProject/
├── README.md                    # 本文件：项目总索引与目录规范说明
├── AGENTS.md                    # 科研写作规范与 AI 协作准则
├── .gitignore                   # 忽略大文件、可下载 ONNX 缓存、凭据与临时产物
│
├── thesis/                      # 【论文正文】按章节组织的当前主稿、评审与历史归档
│   ├── ch1/                     # 第一章主稿（第三版）、参考文献汇总表与多轮评审裁决
│   └── archive/                 # 第一章历次旧初稿、HTML 渲染稿与早期草稿
│
├── design/                      # 【方案与调研】现行主线、第二章规格、历史评审与专题调研
│   ├── current/                 # 当前权威主线（12-07 决策演进 + 12-08 扩充实施计划 + README 索引）
│   ├── ch2/                     # 第二章（系统实现章）路径承诺缓存设计规格
│   ├── reviews/                 # v2–v6_2 历史设计稿与多轮审阅意见
│   ├── research/                # 文献背景、检索机制、ABCD-Cache、StreamCache-Bench 等专题调研
│   ├── figures/                 # 方案与问题背景示意图源文件（.svg / .png）
│   └── archive/                 # 历史归档（含 ch1_pre_1207/ 中的 v6_3 与 12-02~04 记录）
│
├── dataset/                     # 【实验数据集】（原位保留，禁止改名或移动）
│   ├── common/                  # 公共工具与共享代码
│   ├── config/                  # 数据集构建与实验配置
│   ├── contracts/               # 数据契约、字段隔离白名单与 CHANGELOG
│   ├── costs/                   # 阶段耗时、真机三模型标定与 repair_v2/ SQL 注入实测
│   ├── db/                      # 取数库快照与百万行压测库配置
│   ├── embeddings/              # 句向量/块向量索引（cache/ 可重建权重已忽略）
│   ├── events/                  # 原始请求流、更新事件流与 Mooncake/Azure 嫁接流
│   ├── fixtures/                # 固定测试夹具与样例
│   ├── knowledge/               # 检索语料库与分块知识
│   ├── labels/                  # 安全复用标签、分支配对与待用户复核清单 to_review.csv
│   ├── schema/                  # Schema 定义
│   ├── tasks/                   # 任务定义与评测集
│   ├── tools/                   # 只读工具网关与模型标定脚本
│   ├── verify/                  # 原始冻结数据集审计脚本（verify.py --all, 62/62 PASS）
│   ├── v1_long/                 # 【v1.0 扩展集】保留作前后对照
│   └── v1_long_v11/             # 【最新主评测集 v1.1】单快照工作集对齐、午夜日切、高扇出突发与时间置换安慰剂
│
├── sim/                         # 【离散事件仿真与 C1–C4 评测】
│   ├── contracts.py             # 成本画像加载、零泄漏门卫与 8 条硬不变量检测
│   ├── online_cluster.py        # C1 零泄漏在线分簇、风险门控与 plan 槽位绑定使能件
│   ├── set_scheduler.py         # C2 AND-OR 路径集合调度、Q_rep EWMA、RAG Bundle 引用计数与 MILP-OPT
│   ├── maintenance.py           # C3 李雅普诺夫虚拟队列 + 精确 MCKP 与双时间尺度昼夜需求估计器
│   ├── c4_queue_and_runner.py   # C4 校准排队闭环（ACT M/G/4 + LLM 4 档）与 23 指标离线评测器
│   ├── run_v1_long_benchmarks.py# Phase C 预注册锁定（--lock-val）与 210 组一次性盲测（--run-test）
│   ├── tests/                   # 14 项单元测试（含 eval_only 翻转/删除零漂移验证）
│   └── results/                 # Stage 2 与 Phase C（v1_long/）全部落盘结果 JSON/CSV
│
├── exp_motivation/              # 【动机实验】（原位保留，禁止改名或移动）
│   ├── data/                    # 实验输入数据与外部基准缓存
│   ├── figures/                 # 动机实验生成的高清论文插图（被 thesis/ch1/ 主稿直接引用）
│   ├── results/                 # M0–M3 回放、统计与敏感性分析 CSV/MD 结果
│   └── scripts/                 # 实验运行与绘图脚本（依赖 ../dataset）
│
├── literature/                  # 【文献与参考资料】论文原文、解读笔记、学位论文与汇报 PPT
│   ├── papers/                  # 领域顶会/预印本 PDF 原文
│   ├── notes/                   # 文献解读总览与单篇精读笔记
│   ├── theses/                  # 课题组/同方向参考硕博学位论文
│   └── slides/                  # 组会与论文精讲幻灯片
│
└── docs/                        # 【工程、交接与全过程记录】
    ├── 毕设交接_2026-12-08.md   # 最新跨机交接与新会话启动指南
    ├── 毕设开发与实验全过程记录_2026-12-07_to_2026-12-08.md # 完整决策、扩充与实验报告
    ├── cowork/                  # Antigravity × Codex 头脑风暴与裁决持久化记录
    ├── reference_skills/        # 只读科研技能参考库
    └── archive/                 # 历史工具工作区归档
```

---

## 快速核验命令（换机或修改后执行）

```powershell
python dataset/verify/verify.py --all
python dataset/v1_long_v11/verify_v1_long_v11.py
python -m unittest discover -s dataset/costs/tests -v
python -m unittest discover -s sim/tests -v
python -m sim.c4_queue_and_runner --validate-queue
```

---

## 日常维护约定

1. **新增正文章节**：在 `thesis/` 下新建 `ch2/`、`ch3/` 等目录；旧版草稿或渲染用的 `.html` 移入 `thesis/archive/`，每个章节目录尽量只保留 1 份当前主稿。
2. **方案迭代**：现行定案文档放入 `design/current/`，淘汰的旧版本与评审往返记录移入 `design/archive/` 或 `design/reviews/`。
3. **数据集红线**：绝不直接修改 6 个 `v0.3.0` 冻结核心文件；新增实验流或扩充数据统一采用类似 `dataset/v1_long/` 的追加式独立目录与独立校验脚本。
4. **临时产物**：截图、调试脚本统一放入 `.tmp/`（已在 `.gitignore` 中忽略），定期清理，避免堆放在根目录。
