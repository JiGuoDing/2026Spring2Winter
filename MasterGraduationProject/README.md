# 流式智能体的缓存与资源管理

[第一章第六版](thesis/ch1/第一章_改后初稿_第六版.md) · [第二章研究框架](design/ch2/README.md) · [统一数据集](dataset/history/README.md) · [实验与复现](docs/研究版本与复现.md) · [交接记录](handoffs/README.md)

第一章研究哪些计算结果可以安全复用、有限容量下保留哪些结果，以及外部数据更新后哪些步骤需要重做。第二章关注剩余工作如何分配计算资源，以及持续到达的多会话请求如何调度。两章的研究进度不同，下面分别列出已形成的主稿、工作稿和实验记录。

## 按任务找资料

| 任务 | 从这里开始 | 接着查阅 |
|---|---|---|
| 修改第一章 | [第六版改后初稿](thesis/ch1/第一章_改后初稿_第六版.md) · [设计索引](design/current/README.md) | [实验设计](design/research/第一章第六版_导师意见修订_2026-12-22/实验设计.md) · [图表与修改记录](design/research/第一章第六版_导师意见修订_2026-12-22/README.md) · [参考文献表](thesis/ch1/第一章_参考文献汇总.xlsx) |
| 推进第二章 | [研究问题与进度](design/ch2/README.md) · [问题背景工作稿](thesis/ch2/第二章_2.1问题背景与分析_执行反馈下的异构计算资源分配_工作稿.md) | [动机证据](design/ch2/执行反馈下的异构计算资源分配_动机证据_2026-12-28/README.md) · [推理服务操作记录](Qwen4-35B-A3B-service-runbook.md) |
| 构建统一数据集 | [历史数据库](dataset/history/README.md) · [抽样规则](dataset/history/SAMPLING.md) | [业务 SQL](dataset/history/business/README.md) · [跨任务追问](dataset/history/linked30/README.md) · [双机复验和续跑](dataset/history/RUNBOOK.md) |
| 核对实验结果 | [分版本证据索引](docs/研究版本与复现.md#证据索引) · [第一章补充实验](experiments/README.md) | [动机实验](exp_motivation/review_20261222/README.md) · [长流仿真](sim/rekey/README.md) · [真实后端执行](docs/operations/exp3_formal_20261220_1553/README.md) |
| 查文献或整理汇报 | [文献原文和解读](literature/README.md) · [写作手册](顶会论文讲故事工作手册.md) | [往届学位论文](literature/theses/) · [第一章汇报](design/presentations/2026-12-16_第一章导师汇报/) · [导师交流材料](docs/advisor_sync_2026-12-21/) |
| 追溯旧版本 | [第五版对照稿](thesis/ch1/第一章_改后初稿_第五版.md) · [第四版对照稿](thesis/ch1/第一章_改后初稿_第四版.md) | [早期稿件与评审](thesis/archive/README.md) · [设计归档](design/archive/README.md) · [历史交接](docs/archive/README.md) |

## 数据与复现

**生成的数据集和实验结果存放在 gpu04、gpu05，禁止上传 GitHub。** 两台机器的项目路径均为 `/data1/jgd/workplace/agent_trace_dataset/`。先查[分片与恢复说明](docs/operations/数据恢复.md)，再按[复现命令](docs/研究版本与复现.md#复现核验)核对相应版本。

[双领域统一工作负载](dataset/history/linked30/README.md)用于开发和研究动机分析。历史论文实验沿用各自的数据、策略与运行条件。跨任务出现相同计算，只说明存在复用机会，缓存命中和耗时收益需要另行测量。

## 接手与维护

1. 先读[协作规则](AGENTS.md)。保留 `dataset/`、`exp_motivation/` 的原始路径和六个冻结核心文件。
2. 继续已有任务时，在[交接时间线](handoffs/README.md)选择对应记录。按[根目录交接](SESSION_HANDOFF.md)了解第五版和远程联调背景，当前服务和队列状态以现场复核为准。
3. 对照[目录职责](docs/研究版本与复现.md#目录与维护)定位程序和历史材料。新旧结果分开存放，保留原始证据和不占优的比较结果。
