# 流式智能体缓存研究：项目入口

**新 Agent 先读 [AGENTS.md](AGENTS.md)，再按任务选择入口。** 接续已有工作时再读 [SESSION_HANDOFF.md](SESSION_HANDOFF.md)，无需通读历史材料。

## 按任务找资料

| 当前任务 | 入口 | 材料状态 |
|---|---|---|
| 写作或核对第一章（第五版主线） | [第一章第五版](thesis/ch1/第一章_改后初稿_第五版.md) · [重算成本感知 GDSF 里程碑](design/research/第五版第一章_重算成本感知GDSF研究基线里程碑_2026-12-15.md) · [参考文献汇总](thesis/ch1/第一章_参考文献汇总.xlsx) | 现行容量调度采用改进 GDSF。第一、二项实验为仿真，第三项区分受控、真机和组件折算。 |
| 对照历史第四版 | [第一章第四版](thesis/ch1/第一章_改后初稿_第四版.md) · [正文归档](thesis/archive/README.md) | 2026 年 12 月 9 日旧基线对应稿件，保留对照。 |
| 理解方法或修改设计 | [第一章设计索引](design/current/README.md) · [第五版第一章实验设计](design/research/第五版第一章_实验设计_2026-12-11.md) · [第二章实现规格](design/ch2/第一章_路径承诺缓存设计规格_2026-12-04.md) | 第五版主稿配套方法设计与实验方案已完成；第二章路径承诺缓存规格单独维护。 |
| 查数或复现实验 | [证据索引](#证据索引) · [数据集说明](dataset/DATASET_CARD.md) · [多场景评测集 README](dataset/darp_eval/exp3_multiscene/README.md) · [复现命令](#复现核验) | 先核对实验类型、版本与比较条件。 |
| 查运维或专项工作 | [GPU 推理服务说明](docs/gpu02推理服务使用说明.md) · [专项交接](docs/handoffs/README.md) | 服务状态与机器路径只反映当时环境，启停或补跑前重新核验。 |
| 查文献或回溯历史 | [文献解读总览](literature/notes/00_文献解读总览.md) · [设计归档](design/archive/README.md) · [交接与复盘归档](docs/archive/README.md) | 只在有明确溯源任务时查阅。 |

## 证据索引

| 类型 | 可核对的材料 | 口径与范围 |
|---|---|---|
| 动机实验 | [结果与图表](exp_motivation/RESULTS.md) | 区分基准统计、结构重复代理、标定与回放。 |
| 实验一（语义放行） | [表 1-1](sim/results/v5_ch1/exp1_table1_1.csv) | 六组策略各三流。 |
| 实验二（重算成本感知 GDSF） | [预算锁](sim/results/v5_ch1/v5_budget_lock.json) · [逐流汇总](sim/results/v5_gdsf/summary.csv) · [图 1-4](thesis/ch1/figures/异质缓存容量与重算成本对照.png) · [图 1-5](thesis/ch1/figures/重算成本改造的调用与时延分解.png) · [一致性审计](sim/audit_v5_ch1_consistency.py) | 1,064,695 B，七组各三流。统一池相对同算法固定分区降低 20.61%，同池成本改造降低 2.76%。不安全复用分别增加 108 和 2 次。 |
| 历史路径估值 | [归档说明](design/archive/第五版路径估值基线_2026-12-15/说明.md) · [原五策略结果](sim/results/v5_ch1/exp2_summary.csv) · [原淘汰审计](sim/results/v5_ch1/exp2_decision_audit.json) | 归档副本保留原稿及图件，历史结果原位只读。 |
| 实验三（多场景 18 事件 + 4 短流） | [评测规格](design/research/第五版实验三_多场景局部修复评测集规格_2026-12-14.md) · [受控核对](dataset/darp_eval/exp3_multiscene/runs/controlled_01/table1_2_controlled.csv) · [162 轮自主（26B FP8）](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_summary.csv) · [24 轮短流（26B FP8）](dataset/darp_eval/exp3_multiscene/runs/short_24_gemma26b_fp8/table1_3_short_streams.csv) · [P3 生产折算](dataset/darp_eval/exp3_multiscene/runs/live_162_gemma26b_fp8/table1_2_prod_projection.csv) | 短流仅比较原独立估值与路径估值。18 事件 162 轮 + 4 短流 24 轮均采用 `gpu02` 单卡 FP8 `Gemma-4-26B-A4B-it` 实测；`P3` 折算严格标注 `projection_basis="P3_measured_components"` 与本地实测分列。早先 `12B-it` 结果归档于 `live_162_gemma12b` 与 `short_24_gemma12b`。 |
| 混合检索先导（旁支保存） | [先导报告](exp_motivation/hybrid_retrieval_pilot/README.md) · [主回放](exp_motivation/hybrid_retrieval_pilot/integrated.csv) | 回答两路召回/RRF 融合内部复用，独立于实验三正文主线。 |
| 第四版历史基线 | [评测集清单](dataset/v1_long_v12/MANIFEST.json) · [锁定配置](sim/results/v1_long_v12_clean/preregistered_lock.json) · [明细表](sim/results/v1_long_v12_clean/summary_tables.csv) | 保留作历史参照（含实验一复用对照基线）。 |

## 目录与维护

| 目录 | 职责 |
|---|---|
| `thesis/` | 章节主稿（含第 1 章第 4/5 版及 `figures/` 矢量/PNG 图件）与参考文献；早期稿件与评审见 `archive/`。 |
| `design/` | `current/` 存现行设计索引与基线；`research/` 存第五版方法、实验三规格及实验设计；`ch2/` 存第二章规格；历史方案进 `archive/`。 |
| `dataset/` | 冻结核心数据（严禁修改六个 `v0.3.0` 核心文件）、成本剖面（`costs/`）、长流数据（`v1_long_v12/`）与多场景评测集（`darp_eval/exp3_multiscene/`）。保留目录名。 |
| `exp_motivation/` | 动机实验与先导工作（含 `hybrid_retrieval_pilot/` 与 `darp_pilot/`）。保留目录名。 |
| `sim/` | [正式实验二入口](sim/run_v5_gdsf.py)、[GDSF 实现](sim/gdsf.py)、[结果图](sim/plot_v5_gdsf.py)和单测。原入口 run_v5_experiments.py 对应实验一和历史路径对照。 |
| `literature/` | 原文、文献解读、学位论文与汇报资料。 |
| `docs/` | 运维、验证报告、专项交接与历史过程；参考技能库不作为接手入口。 |

## 复现核验

常规接手先做[只读核验](SESSION_HANDOFF.md#7-运行环境硬件红线与只读核验--复现命令)。以下命令供换机或复现任务使用，从 `MasterGraduationProject/` 目录运行。`dataset/` 与 `exp_motivation/` 须保持原位，不修改六个 `v0.3.0` 冻结核心文件：

```powershell
# 全量数据与契约校验
python dataset/verify/verify.py --all
python dataset/darp_eval/exp3_multiscene/verify_exp3_multiscene.py

# 单元测试（仿真引擎 + 实验三在线隔离与机制分离）
python -m unittest discover -s sim/tests -v
python -m unittest dataset/darp_eval/exp3_multiscene/test_exp3_engine.py -v

# 依次核对旧五策略基线、新七策略回放及两版文稿和审计表
python -B -m sim.audit_v5_ch1_consistency --legacy-only
python -B -m sim.audit_v5_gdsf
python -B -m sim.audit_v5_ch1_consistency --check-all

# 独立复现实验二，另存到新目录
$env:OPENBLAS_NUM_THREADS = '1'
$env:PYTHONHASHSEED = '0'
$out = Join-Path $env:TEMP ("v5_gdsf_" + [guid]::NewGuid().ToString("N"))
python -B -m sim.run_v5_gdsf --out $out
python -B -m sim.audit_v5_gdsf --out $out --write-summary
python -B -m sim.plot_v5_gdsf --input $out --out (Join-Path $out figures)
python -B -m sim.plot_v5_retention --out (Join-Path $out figures)
```

实验一与原五策略复现见[归档说明](design/archive/第五版路径估值基线_2026-12-15/说明.md)。实验三见[评测运行指南](dataset/darp_eval/exp3_multiscene/README.md)。复现请使用新输出目录，保留已归档结果。
