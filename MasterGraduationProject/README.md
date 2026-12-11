# 流式智能体缓存研究：项目入口

**新 Agent 先读 [AGENTS.md](AGENTS.md)，再按任务选择入口。** 接续已有工作时再读 [SESSION_HANDOFF.md](SESSION_HANDOFF.md)，无需通读历史材料。

## 按任务找资料

| 当前任务 | 入口 | 材料状态 |
|---|---|---|
| 写作或核对第一章 | [第一章第四版](thesis/ch1/第一章_改后初稿_第四版.md) · [参考文献汇总](thesis/ch1/第一章_参考文献汇总.xlsx) | 第四版是最近已完成的主稿。旧稿与早期评审见[正文归档](thesis/archive/README.md)。 |
| 理解方法或修改设计 | [第一章设计索引](design/current/README.md) · [第二章实现规格](design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md) | 2026 年 12 月 9 日设计规格是第四版对应的设计基线；第二章路径承诺缓存规格单独维护。 |
| 判断是否切换第一章架构 | [12 月 11 日转折提案](design/research/20261211_第一章思路转折点_gemini.md) · [第四版结构审阅](design/research/改后初版_第四版_gemini_审阅意见_20261211.md) | 两份均待作者确认。转折稿提出统一容量预算、可修复种子留存和按需依赖感知局部修复，暂不替换基线。 |
| 查数或复现实验 | [证据索引](#证据索引) · [数据集说明](dataset/DATASET_CARD.md) · [复现命令](#复现核验) | 先核对实验类型、版本与比较条件。 |
| 查运维或专项工作 | [GPU 推理服务说明](docs/gpu02推理服务使用说明.md) · [专项交接](docs/handoffs/README.md) | 服务状态与机器路径只反映当时环境，启停或补跑前重新核验。 |
| 查文献或回溯历史 | [文献解读总览](literature/notes/00_文献解读总览.md) · [设计归档](design/archive/README.md) · [交接与复盘归档](docs/archive/README.md) | 只在有明确溯源任务时查阅。 |

## 证据索引

| 类型 | 可核对的材料 | 口径 |
|---|---|---|
| 动机实验 | [结果与图表](exp_motivation/RESULTS.md) | 区分基准统计、结构重复代理、标定与回放。 |
| 真机标定与执行验证 | [同模型改写](dataset/costs/repair_v2/repair_v2_summary.json) · [计划槽位绑定](dataset/costs/plan_slot_binding_summary.json) · [SQLite 配对执行](dataset/costs/plan_e2e_quality_30.jsonl) | 引用改写结果时注明 SQL 证据是否已可用、是否另计取证成本。 |
| 离散事件仿真 | [评测集清单](dataset/v1_long_v12/MANIFEST.json) · [锁定配置](sim/results/v1_long_v12_clean/preregistered_lock.json) · [盲测汇总](sim/results/v1_long_v12_clean/summary_report.json) · [明细表](sim/results/v1_long_v12_clean/summary_tables.csv) | 结果属于第四版对应基线，不验证待确认的新调度架构。 |
| 依赖感知局部修复 | [先导协议](exp_motivation/darp_pilot/README.md) · [SQL 拓扑审计](exp_motivation/darp_pilot/source_03.json) · [数据库聚合层回放](exp_motivation/darp_pilot/delta_01.json)与[第二轮回放](exp_motivation/darp_pilot/delta_02.json) · [程序化 SQL 门控测试](docs/E2B程序化SQL门控_StageB验证测试报告_2026-12-10.md) | 数据库层、规则渲染与门控测试需分开报告。完整答案层 LLM 对照尚未完成。 |

## 目录与维护

| 目录 | 职责 |
|---|---|
| `thesis/` | 章节主稿与参考文献；被替代的稿件、评审和渲染稿进 `archive/`。 |
| `design/` | `current/` 存基线与配套规格；`research/` 存提案和专题；`ch2/` 存第二章规格；历史方案进 `archive/`。 |
| `dataset/`、`exp_motivation/`、`sim/` | 数据集、动机及先导实验、离散事件仿真。保留目录名和相对路径。 |
| `literature/` | 原文、文献解读、学位论文与汇报资料。 |
| `docs/` | 运维、验证报告、专项交接与历史过程；参考技能库不作为接手入口。 |

作者确认切换路线后再更新入口和状态标签。临时产物放入 `.tmp/`。

## 复现核验

常规接手先做[只读核验](SESSION_HANDOFF.md#只读核验)。以下命令供换机或复现任务使用，从本目录运行。`dataset/` 与 `exp_motivation/` 须保持原位；不直接修改六个 `v0.3.0` 冻结核心文件。生成数据缺失时先查清单和构建脚本。

```powershell
python dataset/verify/verify.py --all
python dataset/v1_long_v11/verify_v1_long_v11.py
python dataset/v1_long_v12/verify_v1_long_v12.py
python -m unittest discover -s dataset/costs/tests -v
python -m unittest discover -s sim/tests -v
python -m sim.c4_queue_and_runner --validate-queue
```
