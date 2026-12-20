# 实验三有效业务窗口联调操作手册

本文区分离线复核、重建同一数据集和再次执行模型三项工作。日常复核优先使用离线路径。运行目录均从毕业设计项目根目录开始。任何新运行均用独立批次。前一批次保留为只读证据。

## 离线复核

使用当前项目 Python 环境，保留断言。重建会在全新目录中校验归档成员、导出表格、用空白评阅表重建、按原始收据独立汇总客户端等待并对账。执行中不启动模型，不访问服务器。输入为当前项目代码、原实验依赖和本目录。没有本地大库时，审计只查询已绑定快照摘要的离线证据，未知 SQL 不会被执行。

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONDONTWRITEBYTECODE = '1'
$pkg = 'docs/operations/exp3_sql_20261220_101928'
$check = ".tmp/dual/check_$(Get-Date -Format yyyyMMdd_HHmmss)"
python -B -m dual_run.window_replay $pkg $check
```

独立重算的 SQL 证据在 `verification/oracle.json`，每个快照绑定 SQLite 文件摘要。重算时对金额按照分累计再汇总，对排名从所有合格门店或大区重新排序。与原查询重复执行的证据分开。需要核对物理库时，在原 gpu04 目录用只读连接验证清单，不把本机旧库当作等价副本。

## 环境和隔离

- Windows 本机是请求发起方。沿用已有 SSH 别名、主机密钥和私钥代理。不要把口令、临时端点凭据、思考文本放入归档。脚本使用临时回环端口，远端授权随进程结束撤回。
- gpu04 依赖 `/data1/jgd/workplace/agent_scale_20261216/app/darp_eval/exp3_multiscene` 内的旧库、模型及代码，使用 `/data1/jgd/workplace/agent_tools_20261216/env/bin/python`。已生成的大库位于 `/data1/jgd/workplace/exp3_sql_20261220_101928/full/db`。本批次不依赖 gpu3090。
- gpu02 用原版 Gemma-4-26B-A4B-it、双卡 BF16。启动前用 `nvidia-smi` 和 `ss` 复核设备、温度、风扇、监听端口。在两张空闲且健康的卡上运行。模型程序会二次检查。实例不对外开放，控制台保持运行。
- 所有路径必须属于本次批次。确认配额、空间、临时目录、占用和共享负载。批次目录权限由 `umask 077` 限定，在线 SQL 使用只读、immutable 和 query_only。保留既有索引、5 秒超时及语句检查。磁盘不足先停在当前阶段，不清理其他文件或服务。

## 复建数据与标定

以下命令说明组件和参数，前置目录、复制、输入摘要及审批条件仍需逐项检查。标定依赖机器当时的负载。若目标是重建本批数据，直接采用归档的标定锁和模板。若重新选档，须在运行任何方法前冻结协议，重新验证测量结果，不能把现有锁当作新测量结果。

1. 本机建新批次 `$id = "exp3_sql_$(Get-Date -Format yyyyMMdd_HHmmss)"` 和 `$r = ".tmp/dual/$id"`，执行 `python -B -m dual_run.candidate "$r/seed"`。比对 `baseline/baseline.json` 中的候选摘要。复制 `baseline/queries.json`、`pilot/templates.json` 到 `$r`。源数据或模板变更须重新审查并生成映射。
2. 在 gpu04 的 `/data1/jgd/workplace/$id` 新目录放置 `dual_run/window_*.py` 中的远端模块和这两个 JSON。保留同名文件。下方为远端各命令的运行环境。

```bash
umask 077
export CUDA_VISIBLE_DEVICES="" TMPDIR="$PWD" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
py=/data1/jgd/workplace/agent_tools_20261216/env/bin/python
```

3. 同锁复建时仅运行 `nice -n 8 "$py" -B -u window_refine.py`，在新目录复制已归档的 `pilot/workload_lock.json`，继续第 5 步。检查原库与构建器摘要，SQLite 版本与文件布局改变可导致物理哈希不一致，此时暂停并重新验证。
4. 若需重新标定，按下面的顺序在两台机器间交替执行。以本批实际分支为例。控制脚本将自动加上旧库 0，不重复传入。先运行三档，再判断是否需要中间档。`window_lock` 专门复核本批粗档均不合格、补测 20 合格的判定，其他结果需单独记录。两次单请求的旧参照各自保留，不能按延迟挑选其中之一。

| 位置 | 命令或动作 |
|---|---|
| gpu04 | 依次运行 `nice -n 8 "$py" -B -u window_db.py 1`，再以 10、50 为参数各一次 |
| 本机 | `python -B -m dual_run.window_pilot $r measure single 1 10 50` |
| gpu04 | 经判定需补测时运行 `nice -n 8 "$py" -B -u window_refine.py` |
| 本机 | `python -B -m dual_run.window_pilot $r refined single 20` |
| gpu04 | `nice -n 8 "$py" -B -u window_plans.py`，将 `pilot_plans.json` 回传至 `$r` |
| 本机 | `python -B -m dual_run.window_lock $r`，冻结并复制 `workload_lock.json` 至远端 |
| 本机 | `python -B -m dual_run.window_pilot $r parallel parallel 20` |

5. gpu04 运行 `nice -n 8 "$py" -B -u window_pipeline.py full >build.log 2>&1`，等待 COMPLETE。脚本依次建库、派生快照、核验物理数据、重算真值、核查维度与分区。保留根目录构建日志及 `full_window_*.json`，仅回传这些文件和 `full/*.json` 至本机相同相对路径。不得把远端全库或私钥加入 Git。
6. 本机执行 `python -B -m dual_run.window_candidate $r`。只有快照、独立结果、业务关系、文档和分区都通过才会签发清单。旧候选与新快照的 SQL 内容相同，旧数值只作语义对照。

## 执行联调

本批次使用单轮。以下服务命令分别保留独立控制台，其他命令按顺序执行。每条命令后检查退出码与输出，失败时先诊断。不要直接运行四轮。重建前需核对端点使用的库摘要、模型配置和负载。

```powershell
python -B -m dual_run.isolated $r
```

新批次仅启动规模化服务。它会先核对九个文件的大小和 SHA-256，再从新基态生成字段枚举。旧式候选仍使用原双端点入口。新端点就绪标志是本批 `endpoints.json`，供下列命令连接。

```powershell
python -B -m dual_run.window_check $r
python -B -m dual_run.experiment3 $r controlled
```

受控阶段使用固定规划，检查 18 个完整四方法块、六个机制边界和真实只读后端。模型阶段复核卡况后，在另一个控制台启动下列服务。参数 `--reasoning` 启用输出解析器。实际请求的思考开关由客户端关闭。输出预算为 16,384，上下文为 32,768，温度为零，前缀缓存关闭。

```powershell
python -B -m dual_run.model $r --cards 1 2 --reasoning
```

确认就绪后串行执行。额外两事件单列。短流只使用本次基态预先标定，历史独立估值与路径估值保留原成本来源。

```powershell
python -B -m dual_run.experiment3 $r autonomous
python -B -m dual_run.experiment3 $r targeted
python -B -m dual_run.retention $r
python -B -m dual_run.experiment3 $r short
python -B -m dual_run.window_delivery $r close
```

- `smoke-*-scale` 内每个事件或序列以 `accepted.json` 指向完整四方结果。中断后核对锁、原始调用与未签收尝试。程序和输入未变时，可重入同一阶段，已签收块保持不变。未签收尝试不得拼到新块。如果配置、证据、代码、预标定或端点版本不一致，另起批次，不能改旧锁。自主回答有误仍按原始收据计入。
- `window_delivery $r close` 核对全部服务日志与本机原始调用。须在关工具服务之前执行。只回收本批次由上述控制台持有的服务。核对批次路径后分别执行 `New-Item -ItemType File -Path "$r/stop-model"` 和 `New-Item -ItemType File -Path "$r/stop-tools"`，等待对应控制台正常退出。复核 GPU、端口、临时凭据撤回、旧服务的健康接口、字段和三条参考 SQL。
- 若要生成新目录的物理清单，`python -B -m dual_run.window_delivery $r stage $newPkg` 依赖同目录下的基线、标定附件、状态文件和构建日志。它用于本次交付打包，不参与实验计时或单独的离线复核。

## 输出表格与评阅

受控组图需要微软雅黑、思源黑体或黑体。图的六个事件对应本批实测，数据变化时需先复核事件标签。在新的报告路径 `$newPkg` 下执行以下命令。各个输出目录和压缩包应当尚不存在。核心原始数据保留在归档中，时延图是派生图片。

```powershell
python -B -m dual_run.trial_report $r "$newPkg/tables"
python -B -m dual_run.window_analysis $r "$newPkg/tables"
python -B -m dual_run.trial_figure "$newPkg/tables"
python -B -m dual_run.window_figure $r "$newPkg/mechanism.png"
python -B -m dual_run.trial_evidence $r "$newPkg/evidence.zip"
```

审阅人只接收 `anonymous.json` 和 `review_template.json`，按照问题、分支、SQL 口径、金额与单位、文档权限和版本逐项复核。在独立副本填写评阅，使用 `trial_report` 的 `--reviews` 选项导入新目录。没有评阅时保留待裁，不能把自动步骤匹配、非空文本或无截断直接记为回答正确。报告中模型路径差异和失败均留在全量表，双通过子集另列。

## 解释和回退

- `pilot/summary.csv` 展示单请求与并发。0 是旧库，1、10、20、50 以十万月订单为单位。首探与预热仅保存在原始记录。图表用客户端等待，服务端仅供诊断。客户端原始字段 `execution_ms` 来自被历史适配器覆盖的 elapsed_ms，与 client_ms 相同，清洗总表剔除了这一重复字段。超时在计量成本内，不能解读为完成查询的耗时。
- `tables/work_delta.csv` 对同一对照的请求做一对一配对。少调成本取基线实测，新增成本取比较方法实测。两者相减并加上共同调用时间差，等于该对照的实测工具等待差。自主模式下请求内容不同还可能来自计划变化，结合 `attribution.csv`、`call_pairs.csv` 和质量材料判断。不要将所有差异归为复用。
- 若要回到旧环境，保留本次库与证据，使用原候选和原服务，按旧验收包说明复核。新旧数值和判分表不能互换。库未替换、旧服务未改配，无需恢复数据库文件。
