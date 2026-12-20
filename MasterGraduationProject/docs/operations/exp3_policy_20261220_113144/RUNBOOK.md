# 联调证据复核与复现手册

**优先离线重建。** 这一过程仅校验与重算归档内的记录，不调用模型、SQL、检索或其他线上服务。需要同一环境下的工程依赖。本次使用 Windows Python 3.14。命令均从 `MasterGraduationProject` 运行，使用普通解释器，禁止 `-O`，否则 Python 会跳过断言。

## 1　离线复核

```powershell
$a = 'docs/operations/exp3_policy_20261220_113144'
$work = Join-Path '.tmp/dual' ('policy_rebuilt_' + [guid]::NewGuid().ToString('N'))
python -B -m dual_run.policy_pack verify $a $work
```

`policy_pack verify` 检查证据包与源码包，再向全新目录解包，重新核对数据清单、四种方法的顺序、起始输入哈希、程序指纹、事件收据、模型与后端日志、业务范围和复用证据。审核器按调用标识核对客户端与服务端记录，检查单次计时闭合及重复计费。重新选择最小合格档，重算各月分布、调用差额、逐方法时延与匿名评阅材料。输出与 [tables](tables/) 逐文件比对 SHA-256。独立运行前可对照 [SHA256SUMS.txt](SHA256SUMS.txt) 检查交付目录。

- [evidence.zip](evidence.zip) 只包含复核所需的输入、逐请求收据、服务器记录、查询真值、资源与恢复记录，不含授权文件、模型权重和数据库二进制。解包文件清单在包内 `evidence.sha256`。
- [sources.zip](sources.zip) 保存对应程序与测试代码，[sources.json](sources.json) 记录哈希。若当前源码已迭代，请在新的工程副本中按归档版本复核。禁止覆盖正在开发的文件。
- 上一批的 [原始收据包](../exp3_sql_20261220_101928/evidence.zip) 单独保留。运行 `python -B -m dual_run.policy_history $work` 可复核旧目录 141 份文件、可对照的 12 条历史执行及八条政策冲突与证据缺失轨迹。
- 需要重新出图时使用 `python -B -m dual_run.policy_figure "$work/reconstructed" "$work/invoice.png"`。图像渲染依赖 Matplotlib 和中文字体，不参与数值表哈希判定。

## 2　各层记录如何对应

| 文件 | 用途 |
|---|---|
| [前后对照](tables/before_after.csv) | 每行对应同一事件、同一方法。缺少旧自主执行时留空。时间差为本次减旧批次 |
| [逐次执行](tables/runs.csv) 与 [交付核验](tables/deliveries.csv) | SQL、检索、推理、局部残差、初态成本、复用与审核状态。时间单位均为毫秒 |
| [模型与证据](tables/evidence.csv) | 生成 SQL、实际查询或复用、文档版本、分支原始标签、纠错与预取 |
| [逐动作](tables/actions.csv) 与 [逐请求配对](tables/call_pairs.csv) | 检查真实请求标识、命中来源、查询内容和三层计时 |
| [工作差额](tables/work_delta.csv) 与 [原因](tables/changes.csv) | 逐事件区分跳过、新增和共同执行。相同查询按出现次序配对 |
| [总体](tables/summary.csv)、[逐对](tables/pairs.csv)、[分集合](tables/effects.csv)、[逐事件](tables/by_event.csv) | 组间差为基线减方法。保留全量、两组步骤共同通过、四组步骤共同通过及交付双通过子集 |
| [标定](tables/calibration.csv) 和 [逐次样本](tables/samples.csv) | 包含首探与预热。中位数、均值与 P95 只取每档 20 次计量 |
| [匿名材料](tables/review.json) 和 [筛查索引](tables/answer_screen.csv) | 仅将前者交给独立评阅人，索引留给协调人。记录数值、单位与证据支持范围。待评阅时不可解释为回答通过率为零 |

`controlled` 固定工具计划，`autonomous` 由模型自主生成。两种执行方式分别统计。`normal` 和 `heavy` 分别表示原负载与高负载，两者均接同一规模化检索配置。客户端的 SQL 与检索等待已包含服务端执行，`database_ms` 是只读执行器内部耗时，含 SQL 检查、打开连接、执行与取数。三者不相加。交付时延包括更新处理、模型、后端请求、模式查询及本地处理。`inclusive_ms` 另含本轮构造初始缓存所需的时间。更新计时包含于本地处理，`local_residual_ms` 还可能含编码、日志等开销。

## 3　如需在新批次重新联调

以下说明用于工程复现。需要已有的 gpu02、gpu04 SSH 别名、gpu04 上原数据服务和对应的只读数据库、gpu02 上原 BF16 权重与两张经检查空闲的显卡。先核对共享资源，避免和其他任务并行压测。新建唯一的 `exp3_policy_YYYYMMDD_HHMMSS` 批次，禁止向已有目录重写结果。主程序不提供正式模式。

1. 在本地新目录放入归档中的 `policy_plan.json`、`baseline.json`、`normal/candidate` 和两份 `policy_profile.json`。高负载配置的 dataset 改成新目录名。gpu04 对应位置为 `/data1/jgd/workplace/<新批次>`。放入同版 `gpu04_service.py`、`invoice_data.py`、`invoice_service.py`、`invoice_full.py`、`invoice_extension.py` 和 `policy_plan.json`。通过哈希检查来源。只写新目录并使用私有文件权限。
2. 本地分别运行 `python -B -m dual_run.policy_run $r normal serve` 和 `python -B -m dual_run.model $r --cards 1 2 --reasoning`，其中 `$r` 是新批次目录，卡号按空闲检查确定。`--reasoning` 仅加载解析器，客户端将思考关闭，启动锁定文件与每轮推理记录均可验证。服务就绪后按顺序运行 `python -B -m dual_run.policy_run $r normal controlled` 和 `python -B -m dual_run.policy_run $r normal autonomous`，最后运行 `python -B -m dual_run.policy_receipts $r normal` 对账。以本批次空标志文件 `normal/stop-tools`、`stop-model` 正常退出。确认进程结束并将空模型标志移至本批次 normal 子目录留档。
3. 在 gpu04 新目录用 `/data1/jgd/workplace/agent_tools_20261216/env/bin/python` 和低调度优先级执行 `invoice_data.py 16 24 32`。临时目录限于批次，禁用 GPU。四月单月库全部就绪后把各 `april*.json` 同步至本地。运行 `python -B -m dual_run.invoice_pilot $r pilot`。前三档无合格档且资源允许，按同样流程构建 40 并运行 `backup`。本次备用档仍低于 5 秒，保留原始方案，再依照有上限的补充规则构造新 `extension.json`，其中 tested 取当批两组实测 summary 合并值，original 和 driver 取方案与扩展脚本的哈希，last 固定为 56。同步至远端，运行 `invoice_extension.py build`，取回单月元数据，在本地运行 `invoice_pilot` 的 `extension` 模式。无合格档即停止，不能参考缓存方法的相对表现修改档位。
4. `python -B -m dual_run.policy_calibration $r --pilot` 复核通过后，把新 `invoice_lock.json` 传到 gpu04 新目录，运行 `invoice_full.py`。生成完整基态及四月更新态，取回 `full` 内的 JSON 和构建日志。执行 `python -B -m dual_run.invoice_pilot $r full` 逐月验证，再运行 `python -B -m dual_run.invoice_candidate $r`。大库保留在 gpu04，不得覆盖原快照。
5. 用 `heavy` 代替第二步的 `normal`，只测同一发票更新事件。确认缓存初态、权限、SQL 和文档版本一致。服务结束后执行 `policy_postcheck` 的 `storage` 和 `services` 两个子命令。分别检查原九库与新两库指纹、原服务读操作和临时授权释放情况。
6. 对新批次归档时，历史对照仍取原目录。先在新交付目录复制历史核验用的 `before.json` 与 `replayed_failures.json`，执行 `policy_history $r --export`。用 `python -B -m dual_run.policy_report $r $a/tables` 生成表格，再执行 `python -B -m dual_run.policy_pack create $r $a`，最后按第一节完成离线重建。新运行的实际时延不要求与归档逐字节相同。
