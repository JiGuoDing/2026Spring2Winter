# 第一章第六版研究基线

[第六版改后初稿](../../../thesis/ch1/第一章_改后初稿_第六版.md) · [实验设计](实验设计.md) · [修改与复核](修改与复核.md) · [第五版原稿](../../../thesis/ch1/第一章_改后初稿_第五版.md)

现行稿以安全复用、统一容量调度和外部更新后的局部重执行为主线。第六版是稿件与证据索引的版本号。归档目录保留运行时的 `v5` 名称，不移动原始实验。旧提案、选型先导和正式批次按下表区分。

## 正式证据入口

| 章节 | 采用的材料 | 读取规则 |
|---|---|---|
| 1.1 | [动机实验复核](../../../exp_motivation/review_20261222/README.md)、[阶段耗时](../../../exp_motivation/review_20261222/evidence/costs.csv)、[六流复用](../../../exp_motivation/review_20261222/evidence/totals.csv)、[固定候选](../../../exp_motivation/review_20261222/evidence/risk.csv)、[分区观测](../../../exp_motivation/review_20261222/evidence/capacity.csv)、[更新配对](../../../exp_motivation/review_20261222/evidence/updates.csv) | 2026 年 12 月 22 日修订。六条流取修正 SQL 结果键后的基线。风险和容量在同一验证流分别观测。第 1.4 节仍为此前批次，不能直接对比两批绝对值。 |
| 1.2、1.4.2 | [安全复用沿革](../实验一_自适应安全复用里程碑_2026-12-21/README.md)、[验证](../../../sim/tool_costs/acceptance/v1/validation.csv)、[正式运行](../../../sim/results/v5_tool_formal_20261221/summary.csv)、[全结果](../../../sim/results/v5_tool_formal_20261221_review/README.md)、[配对区间](../../../sim/results/v5_tool_formal_20261221_review/stats/intervals.csv) | 采用新成本下的 `gate`，暴露预算 2。早期 1.5 仅作对照。 |
| 1.3.1、1.4.3 | [组合改进里程碑](../实验二_组合改进GDSF研究基线里程碑_2026-12-21.md)、[正式运行](../../../sim/results/v5_exp2_combined_20261221_r2/summary.csv)、[全结果](../../../sim/results/v5_exp2_combined_20261221_r2_review/README.md)、[驻留](../../../sim/results/v5_exp2_combined_20261221_r2_review/stats/capacity.csv)、[区间](../../../sim/results/v5_exp2_combined_20261221_r2_review/stats/intervals.csv)、[事后配对](../../../sim/results/v5_exp2_combined_20261221_r2_review/sensitivity/paired.csv) | 采用第二次启动成功的 216 组，优先回收只针对新中间对象。前批八策略与三流先导保留原用途。 |
| 1.3.2、1.4.4 | [正式报告](../../../docs/operations/exp3_formal_20261220_1553/README.md)、[核验记录](../../../docs/operations/exp3_formal_20261220_1553/audit/README.md)、[逐事件](../../../docs/operations/exp3_formal_20261220_1553/events.md)、[留一分析](../../../docs/operations/exp3_formal_20261220_1553/diagnostics/leave_one_out.csv) | 原版 BF16 与真实后端。受控、自主全量、共同通过、计入初态和短流分别解释。 |

## 公式与执行入口

| 位置 | 核对实现 | 对应约束 |
|---|---|---|
| 式（1-1）至（1-2） | [重算估价](../../../sim/gdsf.py) 的 `_gain`、[请求历史与独立估计](../../../sim/unified_byte_scheduler.py) 的 `_independent_gain`、[成本适配](../../../sim/tool_costs/engine.py) | 近期关联请求、难度均值、驻留时按命中计、缺失历史回退。估价与实际服务时间分离。 |
| 式（1-3）与算法 1-1 | [时间戳](../../../sim/safe_reuse.py) 的 `window`、[精确命中与语义候选](../../../sim/c4_queue_and_runner.py)、[统一池路径](../../../sim/unified_byte_scheduler.py) | 存储量为每日通知数乘请求时刻再加 86400 倍累计通知数。差值除以 172800 即暴露量，等号允许。 |
| 式（1-4）、（1-5） | [对象匹配、先验与风险](../../../sim/online_cluster.py) 的 `subject_prior_similarity`、`risk_ucb` 和 `RiskGateC1` | 原始相似度下限先于先验修正。未知跳过反馈，反馈归入原判定时期。 |
| 式（1-6）至（1-8）与算法 1-2 | [共享分摊与临时排序](../../../sim/combined_gdsf.py)、[基础准入](../../../sim/gdsf.py)、[正式策略清单](../../../sim/formal_combined.py) | `effective_bytes` 按引用分摊，`_prepare` 选择超窗项，`_admit` 试选与回滚。暂停项和临时项不改变时钟。 |
| 式（1-9）与算法 1-3 | [分区证明与失效标记](../../../dataset/darp_eval/exp3_multiscene/exp3_engine.py)、[真实执行](../../../dual_run/runtime.py)、[执行与计时](../../../dual_run/trial_engine.py)、[短流](../../../dual_run/retention.py) | 跟踪过滤范围和引用。分区证明失败退回表级。控制优先与等价跨分支查找由增强组共享。 |

## 图表数据

[图表源程序](figures.py) · [数据、表格与来源摘要](chart-data.json) · [论文图件](../../../thesis/ch1/figures/v6/)

| 图表 | 来源与处理 |
|---|---|
| 表 1-1 | 两种模型取相同的 300 条请求，使用未舍入的分阶段均值计算占比。 |
| 图 1-1 | 图源 `fig1-1-risk`。固定 5,065 个候选，左右均按次日全部 7,199 个请求折算。原图 `fig1-1` 保留备查。 |
| 图 1-2、图 1-3 | 生命周期决策图与估价算例，布局、文本和箭头在图源中定义，无实验统计量。 |
| 图 1-4、表 1-2 | [门控指标](../../../sim/results/v5_tool_formal_20261221_review/stats/metrics.csv)按 `normal / gate / all` 筛选。表含仅精确复用，图展示其中八种语义策略。 |
| 图 1-5、图 1-6、表 1-3 至 1-5 | [容量指标](../../../sim/results/v5_exp2_combined_20261221_r2_review/stats/metrics.csv)按环境、字节与策略筛选。分阶段绘制参照减组合方案，容量降幅用未舍入均值计算。[差值复查](../../../sim/results/v5_exp2_combined_20261221_r2_review/stats/contrasts.csv) |
| 图 1-7、表 1-6 | [事件配对](../../../docs/operations/exp3_formal_20261220_1553/tables/event_medians.csv)与[全量分组](../../../docs/operations/exp3_formal_20261220_1553/tables/groups.csv)。图展示受控增强组对本文方法六个非零事件，十二个零差异在图注说明。 |
| 图 1-8、表 1-7 | [逐份交付](../../../docs/operations/exp3_formal_20261220_1553/tables/deliveries.csv)按事件筛选所有组、所有轮次双通过，按组求和，再用[正式对照](../../../docs/operations/exp3_formal_20261220_1553/tables/comparisons.csv)核对。 |

## 复核与复现

从项目根目录使用 PowerShell。校验依赖原项目 Python 环境与 Pandoc，制图另需 Matplotlib、NumPy 和 Microsoft YaHei。以下两条命令只做离线复核，不接入模型和数据库。

~~~powershell
$chapter = 'design/research/第一章第六版_2026-12-21'
python -B "$chapter/verify_history.py"
python -B "$chapter/check_chapter.py"
~~~

[历史复核脚本](verify_history.py)在系统临时目录复制原始依赖与锁定的 17 份论文 Markdown，先比对原件摘要，再运行 `sim.verify_formal_costs` 与 `sim.verify_combined`。实验三在原目录核对清单、源代码与回执，重建结果仅写入独立临时目录。临时副本用完自动释放。[复核输出](history/verification.log)

实验二旧程序的 `guard()` 枚举整个 `thesis` 下的 Markdown。当前项目多了第六版，直接运行该历史校验会得到文件集合差异。原锁未修改。历史文件若有后续实质改动，需找回该批次的对应原件。

复核第五版时另用 `python -B "$chapter/verify_v5.py"`。该[脚本](verify_v5.py)需要本地 Git 包含 `9ddf1fd8b` 与 `d49c07fce`。先按路径估值归档检查 43 个文件，再按第五版交接表检查 135 个基线文件与文档。两份清单要求的实验三引擎和运行器版本不同，不能在同一工作目录同时满足。详见[旧版核验输出](history/fifth-audit.log)与[修改记录](修改与复核.md)。

[当前稿复核脚本](check_chapter.py)检查表格、证据数值、编号、路径及备份。修改稿件后需重新核对，既有留痕以本次交付为准。需要重新出图时，在独立工作副本中运行 `python -B "$chapter/figures.py"`，会重新写出该副本的八套 SVG、PDF、300 dpi PNG 及 `chart-data.json`。建议将其中的表格字符串与稿件逐表比较。源程序不修改正式结果。

## 第 1.1 节修订留痕

修订前的[原稿、图表数据、脚本与清单](history/before-section-1.1.zip)按项目内原路径保存。原论文及源文件的哈希仍适用于修订前快照。动机实验自带的 verify.py 会检查修订前论文，当前稿使用上面的 check_chapter.py，另行核对旧稿和补验数据。只重绘第 1.1 节及同步图表数据时，在独立副本运行 `python -B "$chapter/figures.py" --section11`。原表 1-1 至表 1-6 顺延为表 1-2 至表 1-7。
