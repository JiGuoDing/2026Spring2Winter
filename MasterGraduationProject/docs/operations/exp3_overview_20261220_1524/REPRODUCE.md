# 经营总览专项复核

[主报告](README.md) · [上一轮集成验收](../exp3_integration_20261220_1442/README.md) · [原实验规格](../../../design/research/第五版第一章_实验三_按需局部修复与重计算开销_2026-12-20.md)

## 离线复核

从毕业设计项目根目录运行，保留 Python 断言。验证既有归档无需连接服务器。使用短目录以兼容 Windows 路径长度限制。

```powershell
$reports = 'docs/operations/exp3_overview_20261220_1524'
$id = [guid]::NewGuid().ToString('N').Substring(0,8)
python -B -m dual_run.overview_review verify "$reports/evidence" ".tmp/dual/o-$id"
python -B -m dual_run.replay_previous ".tmp/dual/p-$id" --integration
python -B -m unittest discover -s dual_run -t .
python -B -m unittest discover -s dataset/darp_eval/exp3_multiscene
python -B -m unittest discover -s sim/tests
```

第一个命令校验归档成员和发布清单，逐阶段校验执行批次、四方法顺序、首轮输入、原始草稿、复用、计时、预算和服务端请求。再从原始结果重建七份文件，逐字节比较。第二个命令使用每个历史批次已知哈希的专属源码，复核上次集成批次以及更早的财务和政策专项。不能用本次新程序指纹替代旧锁。保留项目中的原 35 份数据文件和上一轮归档。若日后源码变化，使用[本轮代码快照](evidence/source.zip)在独立工作副本复核。

## 新建非正式专项

以下为再次联调操作，本次已完成。每次均创建独立目录。只需要常规扩容数据，数据准备顺带落地的高负载元数据不启动服务。保持 gpu04 的原数据库、检索背景和服务代码不变。核查 gpu02 的 GPU 占用、温度、风扇、磁盘和端口后再决定卡号和端口。示例选用本次的 1、2 号卡和远端回环端口 18262。

```powershell
$parent = '.tmp/dual/o-' + [guid]::NewGuid().ToString('N').Substring(0,8)
python -B -m dual_run.release $parent
$normal = "$parent/exp3_policy_20261220_113144/normal"
```

两个服务在独立终端运行，使用相同工作目录和变量值。待各自就绪再执行后续命令。

```powershell
python -B -u -m dual_run.isolated $normal
python -B -u -m dual_run.model $normal --cards 1 2 --reasoning --remote-port 18262
```

`--reasoning` 用于拆分推理通道，实际请求关闭思考。模型采用原 BF16 双卡配置。标定按原成本模型覆盖六类基态任务，不开展额外的更新事件测试。四种方法和短流四策略沿用统一入口，唯一额外选择为 `--overview-only`。此参数只支持常规后端的单轮自主事件和短流，拒绝正式运行。

```powershell
python -B -u -m dual_run.retention $normal
python -B -u -m dual_run.experiment3 $normal autonomous --overview-only
python -B -u -m dual_run.experiment3 $normal short --overview-only
python -B -m dual_run.overview_review export $normal "$parent/export"
python -B -m dual_run.overview_review verify "$parent/export" "$parent/rebuilt"
```

保留每次原始记录，通信失败时按原指纹恢复整个未完成块。模型业务错误、截断、遗漏照实记录。结束后仅对该批启动目录创建 `stop-model` 和 `stop-tools` 空文件，等待控制器回收授权和进程，确认显存释放。不得触碰其他推理服务或后台任务。

## 复核口径

- 线上只读取当前模型已收到的工具结果。经营总览的销售和退款分别核对记录笔数、净额，库存核对记录笔数、数量合计。按业务名称和字段配对，不能用全篇出现过某个数字代替对应关系。现行政策决定的分支、检索和 SQL 仍由模型判断。
- 历史回答在缓存准入前接受同一检查，校验过程和两次生成的成本均保留。首次失败最多给一次证据反馈，再失败保留失败记录并排除整答对象，已有合格中间结果仍可参与估值。命中历史回答时核对源文、校验与零调用，不重新生成。
- 离线从冻结真值另行提取三个板块的数字，逐份核对，同时输出查询范围、控制步骤、匿名回答与未裁决评阅表。匿名评阅只使用 `anonymous.json` 和 `review_template.json`，先裁决再看包含方法和耗时的表格。数值缺项检查不能评判自由文本中的全部业务推论。
