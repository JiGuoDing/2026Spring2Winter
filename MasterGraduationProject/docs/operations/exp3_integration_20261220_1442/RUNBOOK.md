# 实验三集成版本运行手册

本手册将[已确认设计](../../../design/research/第五版第一章_实验三_按需局部修复与重计算开销_2026-12-20.md)、[上次验收](../exp3_readiness_20261220_1423/README.md)和本批程序对应起来。以下示例限定单轮联调。正式运行仍需另行安排。所有 PowerShell 命令在 `MasterGraduationProject` 根目录执行，保留 Python 断言。

## 数据和入口

| 用途 | 目录与来源 | 边界 |
|---|---|---|
| 常规扩容候选主测 | `normal`，来自[有效业务窗口](../exp3_sql_20261220_101928/README.md)，9 份只读快照 | 6 类任务，18 个更新，4 条短流。正式计划仅使用规模化检索 |
| 高负载补充 | `heavy`，来自[财务专项](../exp3_policy_20261220_113144/README.md)，2 份只读快照 | 仅四月发票及审计细则更新，单轮四方法，单独归档与汇总 |
| 回答约束及复核依据 | [回答质量专项](../exp3_answer_20261220_1346/README.md) | 线上使用实际工具证据，独立币种真值仅用于离线复核 |

[数据准备](../../../dual_run/release.py)核验两份源归档和候选清单，生成运行用途与快照摘要。父目录名沿用远端高负载数据批次，实际运行由再上一层独立工作目录隔开。禁止复用已写入的批次目录。工具启动时核对远端数据库文件的实际哈希、只读限制、执行器、服务代码、字段和文档目录。常规与高负载 SQL 超时分别为 5 秒和 15 秒，均为保护上限，不规定查询必须跑多久。

[实验入口](../../../dual_run/experiment3.py)负责四种方法、首轮输入一致性、轮换、计费和逐块收据。[执行约束](../../../dual_run/answer_delivery.py)沿用政策和财务联调验证过的同一套检查。固定受控计划无需生成回答。自主执行和短流未命中需要生成时，模型自行规划和提交 SQL 及检索请求。保留原始草稿、反馈、补查成本和最终回答。所有比较方法都遵守相同的业务口径。

## 离线复核

最先执行以下命令。只读取已有证据和本地代码，不连接模型或数据库服务。新建空路径存放重建结果。

```powershell
$report = 'docs/operations/exp3_integration_20261220_1442'
$verify = '.tmp/dual/verify-' + [guid]::NewGuid().ToString('N')
python -B -m dual_run.integration_review verify "$report/evidence" $verify
python -B -m dual_run.replay_previous "$verify/previous"
python -B -m unittest discover -s dual_run -t .
python -B -m unittest discover -s dataset/darp_eval/exp3_multiscene
python -B -m unittest discover -s sim/tests
```

重建依赖项目内原 35 份文件。校验失败时应先比对程序指纹和版本。当前证据目录附带 `source.zip`，便于在独立工作副本核对实验时的源码。历史两个专项使用当时的程序快照分别复核，保留旧清单及旧评分函数。

## 新建非正式批次

```powershell
$parent = '.tmp/dual/check-' + [guid]::NewGuid().ToString('N')
python -B -m dual_run.release $parent
$pair = "$parent/exp3_policy_20261220_113144"
$normal = "$pair/normal"
$heavy = "$pair/heavy"
```

先检查两台主机的连接、磁盘、后台服务、显存、风扇及利用率，确认模型端口空闲。启动器会再次核验两张卡。下例中的 1、2 仅为本次选择。各终端使用相同的工作目录与路径变量。隔离服务控制器各自占用一个终端，启动后核实 `endpoints.json` 与当前进程状态。模型只在完成受控联调、准备标定时需要。

```powershell
python -B -u -m dual_run.isolated $normal
python -B -u -m dual_run.isolated $heavy
python -B -u -m dual_run.model $normal --cards 1 2 --reasoning
```

`--reasoning` 仅开启推理通道解析。客户端关闭思考，温度 0，上下文 32,768，单次输出上限 16,384，最多 16 轮交互，单请求串行，不启用前缀缓存。模型会话授权仅在临时用户配置中保存。不要归档连接配置或服务密钥。

以下命令按序逐个执行，每步成功后再继续。工具已就绪即可执行前两步。断线演练只关闭演练自己的客户端连接，使用单独目录，演练调用不计入任何实验表。

```powershell
python -B -u -m dual_run.experiment3 $normal controlled --backend light
python -B -u -m dual_run.experiment3 $normal controlled
python -B -u -m dual_run.check_recovery $normal "$parent/recovery"
python -B -u -m dual_run.retention $normal
python -B -u -m dual_run.experiment3 $normal autonomous
python -B -u -m dual_run.experiment3 $normal targeted
python -B -u -m dual_run.experiment3 $normal short
python -B -u -m dual_run.experiment3 $heavy autonomous
python -B -m dual_run.integration_review export $pair "$parent/export"
python -B -m dual_run.integration_review verify "$parent/export" "$parent/verify"
```

全部服务访问结束后，在本批对应模型和工具控制器的启动目录分别新建 `stop-model` 和 `stop-tools` 空文件，等控制器正常退出，再核对显存和临时授权回收。不得终止其他进程或改动常驻服务。

## 判分、额外查询和恢复

- **合同专项。** [财务复核模块](../../../dual_run/finance_review.py)在原 7 项参考 SQL 以外，单列人民币子集。独立币种分组按分累加，58 笔、2,131,999.99 元，用于判断 50,000 元门槛。62 笔、原值合计 2,260,941.74 为全币种未折算统计。按提交 SQL 核对时间、状态、有效条件、币种、列、数值与真实请求。证据错误不能仅凭一票人工通过变成双通过。免审与取消回款不套用合同子集。
- **成本。** 新读取照常计入 SQL 调用、数据库和客户端等待，另列 `cny_calls` 与 `cny_client_ms` 供定位，汇总时不得再加一次。财务基态历史整答所需的人民币读取在标定时完成。保留实际请求、查询和结果，按历史回答依赖纳入字节估计，不把它新增为可独立淘汰的中间对象。整答命中交付时不重复计费。
- **匿名评阅。** `anonymous.json` 汇集参考依据、实际提交的查询、文档与模型回答。`review_template.json` 按匿名标识填写回答和口径裁决、评阅人及依据。文本筛查只辅助定位问题，未裁决项不统计为回答通过。步骤通过、完整交付、回答通过和双通过分别报告。
- **断线。** 仅在确认网络或服务故障后重连。相同程序、候选清单、模型及服务配置下复用本批目录，重新执行中断的阶段。四方法块核实收据、摘要与顺序后才能跳过。缺少完整收据时整块重做，保留未完成尝试。业务失败、空答或截断照实计入。标定有完整锁后不重复标定。若程序、数据、提示或后端发生变更，重新准备独立目录和标定。
- **正式测量边界。** 后续另行授权时，准备全新 `measurement` 用途目录，仅采用常规数据的规模化后端。沿用同一执行、反馈与复核逻辑。重新建立本批六任务成本标定。正式计划依次为受控 288 次、自主 288 次、短流 64 次。短流每次有两个交付，正式匿名评阅共 416 份。正式阶段通过 `trial_report` 和 `trial_evidence` 处理，不得使用本次单轮联调专用的 `integration_review`。程序拒绝在联调目录运行正式计划，也拒绝将高负载专项合并到正式批次。
