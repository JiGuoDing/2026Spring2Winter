# MasterGraduationProject 目录索引

本目录用于统筹硕士学位论文的正文撰写、系统方案设计、数据集构建、动机实验、文献调研与工程运维记录。当前已按「正文交付 / 方案设计 / 数据集 / 实验 / 文献 / 工程文档」六大板块完成分层。

> [!IMPORTANT]
> **`dataset/` 与 `exp_motivation/` 须保持原位且不可改名**：`exp_motivation/scripts/` 中的实验脚本（如 `m1_stats.py`、`m2_replay.py`）通过 `ROOT.parent / "dataset"` 强依赖同级相对路径，`.gitignore` 也绑定了这两处的具体文件路径。

---

## 核心入口速查

| 用途 | 入口路径 | 说明 |
|---|---|---|
| **论文当前主稿** | [第一章_改后初稿_第二版.md](thesis/ch1/第一章_改后初稿_第二版.md) | 第一章最新改稿正文（已修正插图相对路径） |
| **主稿审阅评价** | [第一章_总体评价与建议_gemini.md](thesis/ch1/第一章_总体评价与建议_gemini.md) | 对第二版主稿的最新总体审阅与修改建议 |
| **最新设计基线** | [设计方案_v6_3_gemini.md](design/current/设计方案_v6_3_gemini.md) | 当前最新系统设计方案基线（`v6_3`） |
| **算法论证强化** | [设计方案算法_参考文献支撑与问题背景论证强化说明文档_gemini.md](design/current/设计方案算法_参考文献支撑与问题背景论证强化说明文档_gemini.md) | `v6_3` 算法设计与参考文献支撑说明 |
| **数据集总入口** | [dataset/README.md](dataset/README.md) · [dataset/DATASET_CARD.md](dataset/DATASET_CARD.md) | 数据集结构说明、字段契约与版本卡片 |
| **动机实验汇总** | [exp_motivation/RESULTS.md](exp_motivation/RESULTS.md) | M0–M3 动机实验结果总览与图表索引 |
| **GPU 服务运维** | [gpu02推理服务使用说明.md](docs/gpu02推理服务使用说明.md) | `gpu02` 推理服务部署、启停与调用说明 |
| **协作与写作规范** | [AGENTS.md](AGENTS.md) | 科研写作风格、证据约束与协作成员约定 |

---

## 目录结构总览

```text
MasterGraduationProject/
├── README.md                    # 本文件：项目总索引与目录规范说明
├── AGENTS.md                    # 科研写作规范与 AI 协作准则
├── .gitignore                   # 忽略大文件、凭据与临时产物
│
├── thesis/                      # 【论文正文】按章节组织的当前主稿与历史版本归档
│   ├── ch1/                     # 第一章最新主稿、参考文献汇总表与最新审阅建议
│   └── archive/                 # 第一章历次初稿、HTML 渲染稿、问题背景草稿与早期修改意见
│
├── design/                      # 【方案与调研】算法设计演进、迭代审阅与机制调研
│   ├── current/                 # 当前冻结/最新基线方案（v6_3）及算法论证强化文档
│   ├── reviews/                 # v2–v6_2 历史设计稿与多轮「交给 Gemini 迭代」审阅意见
│   ├── research/                # 文献背景写法、候选检索、ABCD-Cache、StreamCache-Bench 等专题调研
│   ├── figures/                 # 方案与问题背景示意图源文件（.svg / .png）
│   └── archive/                 # 早期设计原型（design_old / design_prototype）、截图与辅助汇总
│
├── dataset/                     # 【实验数据集】（原位保留，禁止改名或移动）
│   ├── common/                  # 公共工具与共享代码
│   ├── config/                  # 数据集构建与实验配置
│   ├── contracts/               # 数据契约与接口规范
│   ├── costs/                   # 阶段耗时与真机成本标定数据
│   ├── db/                      # 业务/压力测试 SQLite 数据库
│   ├── embeddings/              # 向量索引与重排模型缓存
│   ├── events/                  # 请求流、更新事件流与外部 trace
│   ├── fixtures/                # 固定测试夹具与样例
│   ├── knowledge/               # 检索语料库与分块知识
│   ├── labels/                  # 复用安全性与影响标注构建模块
│   ├── schema/                  # Schema 定义
│   ├── tasks/                   # 任务定义与评测集
│   ├── tools/                   # 只读工具网关与模型下载等辅助脚本
│   └── verify/                  # 数据审计与一致性校验脚本
│
├── exp_motivation/              # 【动机实验】（原位保留，禁止改名或移动）
│   ├── data/                    # 实验输入数据与外部基准缓存
│   ├── figures/                 # 动机实验生成的高清论文插图（被 thesis/ch1/ 主稿直接引用）
│   ├── results/                 # M0–M3 回放、统计与敏感性分析 CSV/MD 结果
│   └── scripts/                 # 实验运行与绘图脚本（依赖 ../dataset）
│
├── literature/                  # 【文献与参考资料】论文原文、解读笔记、学位论文与汇报 PPT
│   ├── papers/                  # 领域顶会/预印本 PDF 原文（36 篇）
│   ├── notes/                   # 文献解读总览与单篇精读笔记（.md / .html）
│   ├── theses/                  # 课题组/同方向参考硕博学位论文（.pdf / .md）
│   └── slides/                  # 组会与论文精讲幻灯片（.pptx）
│
└── docs/                        # 【工程与过程文档】环境运维、开发全过程记录与只读参考技能库
    ├── reference_skills/        # 只读科研技能参考库（原 Paper/skills）
    └── archive/                 # 历史工具工作区归档（workbuddy）
```

---

## 各目录内容详解

### 1. `thesis/` — 论文正文与版本归档
- **[thesis/ch1/](thesis/ch1/)**：存放当前可直接继续修改和评审的正文核心文件，包括主稿 [第一章_改后初稿_第二版.md](thesis/ch1/第一章_改后初稿_第二版.md)、[第一章_参考文献汇总.xlsx](thesis/ch1/第一章_参考文献汇总.xlsx) 与 [第一章_总体评价与建议_gemini.md](thesis/ch1/第一章_总体评价与建议_gemini.md)。
- **[thesis/archive/](thesis/archive/)**：集中归档早期初稿、HTML 预览/图解版本与早期修改意见，避免与主稿混淆。

### 2. `design/` — 系统设计演进与专题调研
- **[design/current/](design/current/)**：当前最新方案基线（`v6_3`）及与之配套的算法/参考文献支撑说明。
- **[design/reviews/](design/reviews/)**：保留 `方案设计_v2` 至 `v6_2` 的演进轨迹、各轮审阅意见以及针对动机实验/数据集/逻辑容量的专项讨论稿。
- **[design/research/](design/research/)**：集中放置流式智能体落地案例调研、检索机制调研、ABCD-Cache 演进、自建数据集可行性评估与系统建模调研文档。
- **[design/figures/](design/figures/)**：机制示意图与问题背景演化图（`.svg` 与 `.png`）。
- **[design/archive/](design/archive/)**：早期原型讨论与开题幻灯片源文件（`design_old/`、`design_prototype/`）、页面截图（`_shots/`）及早期文献/章节摘要（`tmp_summaries/`）。

### 3. `dataset/` — 数据集与标定体系
- 完整的数据集构建、标注、真机成本标定与审计目录；详见 [dataset/HANDBOOK.md](dataset/HANDBOOK.md)、[dataset/PAPER_MAP.md](dataset/PAPER_MAP.md) 与 [dataset/REPORT.md](dataset/REPORT.md)。
- 含敏感凭据文件（`.env`）与可重建大文件（均已由 `.gitignore` 管理）。

### 4. `exp_motivation/` — 动机实验与论文插图
- 包含 M0–M3 动机实验脚本（[exp_motivation/scripts/](exp_motivation/scripts/)）、原始数据（[exp_motivation/data/](exp_motivation/data/)）、汇总结果（[exp_motivation/results/](exp_motivation/results/)）与输出插图（[exp_motivation/figures/](exp_motivation/figures/)）。
- [thesis/ch1/第一章_改后初稿_第二版.md](thesis/ch1/第一章_改后初稿_第二版.md) 中的图 1-1 与图 1-2 直接引用 `../../exp_motivation/figures/...`，重新跑图后正文引用会自动更新。

### 5. `literature/` — 文献原文、笔记与参考论文
- **[literature/papers/](literature/papers/)**：相关论文 PDF 原文（含 KV Cache、Agentic Caching、RAG Cache 等方向及 `make-08-00030.pdf`、`murakkab.pdf`）。
- **[literature/notes/](literature/notes/)**：系统整理的文献解读总览（[00_文献解读总览.md](literature/notes/00_文献解读总览.md)）及各篇精读笔记。
- **[literature/theses/](literature/theses/)**：课题组及相近方向参考毕业论文。
- **[literature/slides/](literature/slides/)**：汇报与论文精讲 PPT（如 `Murakkab_OSDI26_中文.pptx`）。

### 6. `docs/` — 运维指南、过程记录与参考库
- **[docs/gpu02推理服务使用说明.md](docs/gpu02推理服务使用说明.md)**：远程 GPU 推理服务的环境配置与操作说明。
- **[docs/毕设数据集与动机实验开发全过程记录_2026-11-28.md](docs/毕设数据集与动机实验开发全过程记录_2026-11-28.md)** 与 **[docs/毕设交接_2026-11-27.md](docs/毕设交接_2026-11-27.md)**：阶段性开发日志与上下文交接记录。
- **[docs/reference_skills/](docs/reference_skills/)**：只读科研技能参考库（详见 [docs/reference_skills/README.md](docs/reference_skills/README.md)）。
- **[docs/archive/workbuddy/](docs/archive/workbuddy/)**：早期辅助渲染脚本与历史记忆归档。

---

## 日常维护约定

1. **新增正文章节**：在 `thesis/` 下新建 `ch2/`、`ch3/` 等目录；旧版草稿或渲染用的 `.html` 移入 `thesis/archive/`，每个章节目录尽量只保留 1 份当前主稿。
2. **方案迭代**：新定稿或迭代稿放入 `design/current/`，淘汰的旧版本与评审往返记录移入 `design/reviews/`。
3. **新增文献与代码**：PDF 论文放入 `literature/papers/`，解读放入 `literature/notes/`；后续若有系统原型代码，可在根目录新增 `src/`。
4. **临时产物**：截图、浏览器调试目录、临时抓取脚本统一放入 `.tmp/`（已在 `.gitignore` 中忽略），定期清理，避免直接堆放在根目录。
