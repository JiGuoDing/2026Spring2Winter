# 实验三正式批次执行与恢复

本批从 2026-12-20 15:54（UTC+8）开始。研究目标为环境更新后安全减少后端重计算。正式数据只读，输出落在独立目录。审计与生成隔离，避免将评估事实表传给模型。论文暂不修改。

- [冻结实验设计](../../../design/research/第五版第一章_实验三_按需局部修复与重计算开销_2026-12-20.md) · [前置验收](../exp3_cache_check_20261220_1545/README.md) · [评阅口径](review/criteria.md)
- [启动前清单与顺序](evidence/before.json) · [源码快照](evidence/source.zip) · [人工记录](logs/journal.md) · [控制器日志](logs/operations.jsonl) · [已签收块清单](logs/blocks.jsonl)

## 本机恢复位置

项目根目录下 `.tmp/dual/m201553/exp3_policy_20261220_113144/normal` 为本批正式工作目录。每阶段 `formal-阶段-scale` 下的每个事件轮次有单独目录。确认 `accepted.json` 的配置、摘要和顺序与结果文件一致后，该块才算完成。每个已签收块在 `.tmp/dual/m201553/checkpoints` 有额外副本。前置环境、输入及代码均按清单锁定。源码处于含既有变更的工作区，复核时用快照与清单，不单独依赖 Git 提交号。

1. 恢复前检查本机进程和两台服务器、控制器操作日志、实时输出及已签收块。已有进程运行时不要重复启动。仅在确认网络或服务故障后恢复。失败尝试单独留档，不用后续成功记录覆盖。终版保留原始收据与复核产物。
2. 工具控制器 `dual_run.isolated` 在 gpu04 用隔离目录连接已锁定的 9 个快照和知识库。正式业务仅使用规模化后端。推理控制器 `dual_run.model` 在 gpu02 独占已验证空闲的两张卡，BF16，32,768 上下文，16,384 单次输出上限，关闭思考与前缀缓存。启用推理通道解析。控制器退出后，连接授权失效。重建同一服务前需再查设备和启动约束。
3. 在本批目录执行 `python -B -u -m dual_run.experiment3 <目录> controlled --formal`，共 72 块。完成后，协调程序检查全部收据及硬件，再启动模型和一次独立的 `dual_run.retention` 标定。保留 `precalibration/lock.json`，不二次标定。按相同入口依次运行 `autonomous --formal` 共 72 块、`short --formal` 共 16 块。仅已签收且核验相符的块可以跳过。阶段结束后使用 `trial_audit.read_phase` 核验请求唯一性、客户端和服务端时间、首轮输入、方法顺序与预算。
4. 归档用 `dual_run.trial_evidence`，汇总用 `dual_run.trial_report`，均带 `--formal`。先留存匿名资料，独立记票后用 `--reviews` 生成结果。复算需另外建立空目录，原始归档不改写。推理和工具控制器只回收本批临时资源。
