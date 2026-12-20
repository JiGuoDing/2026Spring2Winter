# 实验三执行与复核手册

所有命令在 MasterGraduationProject 项目根目录使用 PowerShell。默认入口仅执行联调。本文中的正式运行段只供另行授权后使用。旧的 dual_run.protocol 命令和原多场景入口保留用于查阅历史实现。

## 一、仅离线复核

不连接服务器，不需要模型。Python 3.14 标准库可做核心核验，分解图另需 Matplotlib。先由原始数据生成候选目录，再解压证据，不能覆盖已有目录。压缩包不含数据库、密钥、运行时凭据或模型内部思考。

```powershell
$evidence = 'docs/operations/exp3_accept_20261220'
$root = '.tmp/dual/verify_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
$env:PYTHONIOENCODING = 'utf-8'
python -B -m dual_run.candidate $root
Expand-Archive -LiteralPath "$evidence/evidence.zip" -DestinationPath $root
python -B -m dual_run.trial_report $root "$root/rebuilt"
python -B -m dual_run.trial_figure "$root/rebuilt"
```

复核同一版本时比较 rebuilt 内的 CSV、summary.json 和匿名材料的 SHA-256。图像使用的字体、Matplotlib 版本可能影响二进制结果。evidence.sha256 可独立核对包内文件。未完成的尝试仅保留单方法记录，无 accepted.json 引用，汇总不采纳。before_branch_fix.zip 是分支修正前的工程诊断材料，仅含受控和自主检查，不能混入当前四阶段重建。

## 二、部署和联调

1. 另建全新目录，所有终端使用同一个绝对路径或同一个项目下的相对路径。选择未使用过的目录名，避免覆盖测试、引用错误凭据或触发原停止标记。先运行 `python -B -m dual_run.candidate $root`，检查 35 文件、18 事件、7 项核验和候选摘要。禁止用 Python 的 -O 关闭断言。
2. 先检查 gpu02 空闲卡、剩余内存及 8000 端口，检查 gpu04 上预先部署的两套工具、快照和检索配置。gpu02 的 0 号卡有历史故障，本次未用。模型服务需要两张空闲健康卡。本次使用 1 和 2，后续以当时核验为准。SSH 由本机现有别名和可信主机记录提供。
3. 在独立终端运行 `python -B -u -m dual_run.isolated $root`，等轻量和规模化两个候选服务就绪。它们仅监听远端回环地址，使用原数据库和候选语料的隔离目录。保留原 18764、18765 服务。另一个终端运行 `python -B -u -m dual_run.model $root --cards 1 2 --reasoning`，等 Ready。此处选项启用响应解析器，业务推理仍明确关闭思考；启动时和运行时均检查前缀缓存。保持两个控制进程在线。
4. 在第三个终端逐行执行。每一步成功后再进行下一步。推理与工具服务共用本批次，工具访问真实计时。每次方法试验都从基态重新构造自己的历史缓存。短流共享事前标定的不可变历史对象内容，保留选择和验证过程。只读接口的健康与字段探测不进入 SQL 或检索计数。

```powershell
python -B -m dual_run.experiment3 $root controlled --backend light
python -B -m dual_run.experiment3 $root controlled
python -B -m dual_run.experiment3 $root autonomous
python -B -m dual_run.retention $root
python -B -m dual_run.experiment3 $root short
python -B -m dual_run.trial_report $root "$root/check"
python -B -m dual_run.trial_figure "$root/check"
python -B -m dual_run.trial_evidence $root "$root/check.zip"
```

每组四个方法或策略全部完成并对账后签收。SSH 中断时先核对服务与锁定配置，按相同命令恢复。校验器会跳过同配置已签收的完整块，缺失的整组重新执行。配置、模型、后端、校准或程序发生变化时另开目录。保留业务失败。客户端的真实 SQL、检索和字段请求与服务器记录按编号、种类、服务端耗时关联。复核报表按签收记录重建，不以进程控制台最后一行判断成功。

## 三、正式测量入口（本次未执行）

新建独立根目录并重新完成候选构建、资源核查和服务启动。用同一程序和后端版本，串行执行。先核对过去验收记录或在相同环境复验。联调输出不得复制到正式目录，独立标定一次。受控阶段无需模型，正式开始自主测量前复查模型。隔离工具控制器有 5 小时生命周期，模型控制器有 14 小时生命周期。若服务退出，在同一配置下恢复服务再续跑，不能绕过指纹校验。

```powershell
python -B -m dual_run.experiment3 $root controlled --formal
python -B -m dual_run.experiment3 $root autonomous --formal
python -B -m dual_run.retention $root
python -B -m dual_run.experiment3 $root short --formal
python -B -m dual_run.trial_evidence $root "$root/raw.zip" --formal
python -B -m dual_run.trial_report $root "$root/unreviewed" --formal
```

计划数为 288、288、64。按事件、轮次、方法进行唯一性核查。短流每次有两个交付，故正式匿名评审共 288 + 64 × 2 = 416 份。完成服务访问后，在对应控制器根目录各创建一次 stop-model、stop-tools 空文件，等待本次临时进程正常收尾。核查 GPU 释放、临时授权文件回收和原有服务健康。历史批次的停止文件保留不动。

## 四、匿名裁决与统计

只向评阅人分发 anonymous.json 和 review_template.json。不可分发包含方法、用时、位置与匿名编号映射的 deliveries.csv。匿名编号由批次、事件、轮次、位置、角色和回答摘要生成，按摘要排序。回答原文可能自然提及已知事实。自动数值提取与单位提示只帮助定位，存在格式差异、舍入、同值异义和遗漏的可能，必须回读原文。

在评阅表副本逐项填写 answer 和 scope，取值 pass、fail 或 pending。answer 判断最终回答是否有必要结论、正确数值单位、证据及业务范围，scope 判断等价查询和实际分支是否满足要求。保留 reviewer、basis、omissions、errors、unsupported。已裁决项必须给出评阅人和依据。通过口径裁决不能补回真实缺失的结果、控制信息或证据。无法确定时保留 pending。评阅表另存 decisions.json，禁止修改原始答卷。重新生成到独立目录。

```powershell
python -B -m dual_run.trial_report $root "$root/reviewed" --formal --reviews "$root/decisions.json"
python -B -m dual_run.trial_figure "$root/reviewed"
```

- groups.csv 是各组全量质量与成本。n 为方法执行数，短流要求双方通过。累计毫秒、调用、字节与单任务中位数分列。未裁决时不解释回答通过率。verified、unverified、unsafe 包含实际复用，historical、within_request 仅拆分工具复用，整答命中另列 resp_hit。
- tasks.csv 与 deliveries.csv 分别按执行和交付列示。matched 仅对应结果和关键证据匹配，steps 另检查控制与查询口径，dual 要求步骤、回答及复用均通过。schema 为业务交付路径内字段请求数，其耗时进入其他部分。分解图的两个横轴尺度不同，底图放大模型外时间。
- pairs.csv 为基线减比较方法的逐轮差，event_medians.csv 先按事件取中位数，comparisons.csv 对事件等权平均。带 total_saved 的字段为配对总量差，fraction 为总量差除以同集合基线总量。零分母与空集合留空。all_runs 含失败，both 和 four 分别为比较双方和四组共同满足，steps 与 dual 分别要求步骤通过和双通过，all_rounds 再要求同一事件的四轮都有效。正式重点解读 both_all_rounds，四方交集并列。
- attribution.csv 列每个净差异的请求与依据。正号表示基线多做，负号表示比较方法增加。control_probe 为完整重执行额外检查仓配异常通告，same_request 为本请求内重用，different_plan 只说明路径不同。sensitivity.csv 按任务、结构、更新影响以及逐任务剔除复算，不能把短流或重复轮次当作独立事件。
