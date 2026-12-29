# 历史数据库复建与续跑

## 12 月 29 日 13 时 13 分，92 卷队列已结束

**原件、分机签收、预读、主解码、按卷复验、预读复用、逐页复核和全表连接全部正常收尾。** [收尾证据](results/final_evidence29.json)及[双机归档回执](results/final_evidence29_storage.json)位于两机的 `phase2_20261225/final_evidence29` 对应清单中。下方进程号和恢复命令只用于追溯，勿重复启动。原 236 页剩 160 页，重跑相同的分卷无法补齐。最新结论见[期初准入与十万条统一负载](ADMISSION_AND_SCALE29.md)。

先运行本机只读进度检查。第二行进行本轮补充的 4 个边界测试，与下方 106 个测试合计 110 个。后续命令按需复核第 92 卷，部分需要连接两台服务器。保留断言，不携带写入参数。

```powershell
python -B -S status_parallel29.py
python -B -X utf8 -m unittest test_closing_review29
python -B -X utf8 history_checkpoint_late29.py --verify
python -B -X utf8 identity_move29.py 92
python -B -X utf8 frame_proposal29.py 92
python -B -X utf8 check_union29.py 92
python -B -X utf8 closing_review29.py 92
python -B -X utf8 final_evidence29.py
```

## 12 月 29 日中午，逐页复核、双机连接和十万条统一工作负载

[当前证据及适用范围](ADMISSION_AND_SCALE29.md)分别给出正文、身份、抽样分母和业务重复的判据。进入 `dataset/history`，项目 Python 3.12 保留断言。只读进度不访问远端或重读大归档。

```powershell
python -B -S status_parallel29.py
```

先查看原件已核数、原件分机回读、主解码数、逐页复核批次和全表连接批次。后两者可能落后。旧的 `status_late29.py` 只读到 58,630 条负载。[前 74 卷补充签收](results/extended_check29_storage.json)独立于原主流程的 60、80、92 卷节点。前 74 卷包括前 60 卷，额外存了 61 至 74 卷的核验证据。主程序的正式指针不会为此改动。后续补充判定以 [frame_proposal29_progress](results/frame_proposal29_progress.json) 最新大于 74 的节点为准。若只看到 60，先读 [extended_check29](results/extended_check29.json)。

以下任务在原五个后台进程之外启动。进程号只用于本次查证。日志在 `private/logs` 下同名前缀的 `.out` 和 `.err`。先核对进程命令行、上游签收及日志，进程尚在或已正常结束时不要重复启动。只在未完成且原进程已退出时以新日志文件恢复对应命令，保留旧回执与目录。预读与复用均为可选加速，原件与主解码可独立运行。

| 工作 | 本次进程及日志前缀 | 恢复参数 |
|---|---|---|
| 预读结果复用 | 68648 historyReuse29a | `history_reuse29.py --follow` |
| 身份、正文与增补配额复核 | 60804 frameProposal29a | `frame_proposal29.py --follow` |
| 后续签收时在 gpu04 只读复核 75 层 | 56400 followUnion29a | `follow_union29.py --follow` |

主解码与复核不会把预读结果计两次。若提前退出，核实 6 小时等候上限和上游状态，检查两个主机的目标目录与回执。禁止覆盖已有目录或在未查清冲突时补签。第 80 或第 92 卷的两机回读与全表连接分别完成后，用对应数字替换下文复验参数 60。独立的第 74 卷只用 `extended_check29.py` 复验。原件和主解码的恢复命令见下一节。

以下是已有证据的只读复验。涉及远端回执，需要双机连接。无需在每次读进度时都执行。存储目录均在两机 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225` 下。大归档按卷分机存放，增补和复核清单分别见 `admit_open29`、`opening_review29`、`extended_check29`、`frame_proposal29_*` 与 `check_union29_*`。工作负载分机保存到 `unified_grow29`，文件归属见 [grow29_storage](results/grow29_storage.json) 的 files 字段，分析证据镜像在 `repeat_growth29`。

```powershell
python -B -X utf8 admit_store29.py
python -B -X utf8 opening_review_store29.py
python -B -X utf8 extended_check29.py
python -B -X utf8 frame_proposal29.py 60
python -B -X utf8 check_union29.py 60
python -B -X utf8 grow_store29.py
python -B -X utf8 repeat_store29.py
```

负载已完成独立复核和分机回读，勿再开执行器或追加相同用户。数据生成与本机审查见[完整说明](grow29/README.md)。以下命令仅验证分析结果，按依赖顺序逐字节对照。旧版、本版都是同一负载的累积版本，不得拼接或相加。

```powershell
python -B -S -X utf8 stability29.py track29_w12
python -B -S -X utf8 stability29_steps.py track29_w12
python -B -S -X utf8 stability29.py grow29
python -B -S -X utf8 stability29_steps.py grow29
python -B -S -X utf8 stability29_added.py
python -B -X utf8 repeat_gap29.py
```

本机核验的反例和边界测试保留在以下模块中。

```powershell
python -B -X utf8 -m unittest test_admit_open29 test_history_reuse29 test_countercases29 test_cross_open29 test_missing_follow29 test_conflict_body29 test_frame_proposal29 grow29.test_audit grow29.test_cohorts test_stability29 test_stability29_steps test_inside_review29 test_check_union29 test_repeat_gap29 test_missing_directive29 test_inside_path29
```

## 12 月 29 日 11 时 16 分后，完整修订补查与统一请求扩充

11 时 46 分补记。父链扫描与 `parent_store29.py` 均已结束并完成[回读](results/stable_parents29_storage.json)，无需重启。下表中的这两行保留来源。新增代码共 115 项测试通过。预读程序的首次观察记录另用主核验程序做了只读复算，是否被运行中的主流程采纳以 `status_late29.py` 的 primary confirmed 数为准。

[证据和讨论记录](IDENTITY_AND_TRACKING29.md)以第五卷累计结果为配额试算参照。都在 `dataset/history` 下用项目 Python 3.12 运行。保留断言，禁止优化模式。以下命令只读取现有结果。前一条不发起网络请求，后一条需要能访问双机。

```powershell
python -B -S status_late29.py
python -B -X utf8 track_delivery29.py track29_w12
```

**先看当前进程、日志、签收和磁盘。** 本机后台均使用隐藏窗口。以下是启动记录，进程可能已退出，进程号可能复用。按完整命令行核对，勿重复启动、终止或覆盖。日志在 `private/logs/` 下同名前缀的 .out 和 .err 文件中。动态进度使用 UTC，不能表示机器此刻仍活跃。

| 环节 | 初始进程号与日志前缀 | 原进程退出且已查清原因后的入口 |
|---|---|---|
| 92 卷本机断点读取、校验原件 | 63512 historySource29a | `history_source29.py --fetch` |
| 分机传输、原件回读 | 70140 historyShip29a | `history_ship29.py --follow` |
| 各机解码，主流程校验观察记录 | 24896 historyResolve29a | `history_resolve29.py --follow` |
| 等待连续前缀，按阶段双机签收 | 38864 historyCheckpoint29a | `history_checkpoint_late29.py --follow` |
| 可选并行预读 | 2696 historyAhead29a | `history_ahead29.py --follow` |
| 1,329 页补查父链 | 31092，原一次性提取 | 先查看 `private/tail3108/stable_identity29_source.json.gz`，不自动重开全表扫描 |
| 等待父链提取、复验并存两机 | 51068 parentStore29a | `parent_store29.py --follow` |

主流程按原件、签收、解码和证据版本四个口径报告。指针 `results/history_checkpoint_late29_progress.json` 中 report 对应最新一次完成连续前缀核验的累计版本。主流程退出后才可用 `history_checkpoint_late29.py --verify` 复验该指针，两种模式共用锁。原件在两台服务器 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/revision_feb29_*` 下按卷分布，解码证据在两机 `opening_late29_*` 下各保存一份。SSH 返回异常时先复查该主机目录、清单和回执；若已有目录却没有本机回执，不能重传覆盖。

预读只处理已通过分机回读、且排在当前任务与另一个尚未处理的任务之后的原件。每机至多两个额外低优先级 CPU 任务，结果先写在 `private/tail3108/supplement29/ahead29`。仅在仍有间隔时通过独占硬链接把经核验的观察记录交给主流程。主流程自行核对归档、解码程序、参数、修订和正文摘要，独立生成验证记录。只把主流程和累计双机清单计入进度，预读数字不可相加。辅助进程异常时先检查主流程，原任务可独立运行。父链任务使用既有 289 个月分区，补充核对命令为 `stable_identity29_parent_check.py --validate-inputs`，结果生成后用 `--check` 复验，不重扫原分区。

**已完成的独立核查。** 依次见 `identity_matrix29`、`anchor_restore29`、`sampling_audit29`、`identity_bracket29`、`identity_changes29`、`identity_heat29` 和 `identity_track29` 对应的 `results/*_storage.json`。用 `python -B -X utf8 identity_seven29.py` 或 `python -B -X utf8 identity_move29.py 5` 复算本地证据。若以后复核第 81 卷的改名记录，用届时已签收且包含该卷的累计前缀编号。首次写入新编号须加 `--save`。不准把期后事件用作抽样筛选条件。

**统一工作负载。** 开发版本 `track29_w12` 已由 `track_delivery29.py` 完成双机回读。gpu04 保存请求、私有参数、用户及规则，gpu05 保存回执、待办和分批执行依据。各版累积且互相重叠。按[生成与复验说明](track/README.md)复验，再运行 `python -B -X utf8 -m track.overlap` 核对更早到达的首步计算。常规请求与复查不拆流。

## 12 月 29 日 11 时，二月补证、候选外事件回放与业务目录

**11 时 09 分，表内六项队列均已完成。** [名册外一月签收](results/queue_jan_storage29.json)与[交叉复查回读](results/queue_review29_storage.json)均有两机回执。以下命令用于追溯，不需再次启动。主表读数和名单外状态分开核对。

先在 `dataset/history` 用项目 Python 3.12 运行 `python -B build_status29.py`，只读取本地签收记录和进度。禁止加 `-O`。时间戳为 UTC，本文记录用北京时间。核对进度文件时间和 `private/logs` 下同名的 `.out`、`.err`，必要时再核查本机命令行。状态时间仅说明上次写入。进度文件不证明进程仍在运行，某个区间下载完成也不代表对应页面已验证。

| 工作 | 程序及原启动参数 | 日志前缀 | 判定完成的证据 |
|---|---|---|---|
| 原候选二月正文补证 | `feb_read29.py --follow` | febRead29b | [2,515 页结果](results/feb_read29.json) |
| 二月分卷复验与交替存放 | `feb_store29.py --follow` | febStore29a | [68 卷签收](results/feb_store29_progress.json)及[两机目录](results/feb_store29.json) |
| 原候选累计核验 | `checkpoint_delivery29.py --follow` | checkpointFeb29a | [两机签收与原表独立关联](results/opening_feb29_storage.json) |
| 名单外一月快照 | `queue_jan_read29.py --follow` | queueJanRead29a | `queue_jan_read29_progress.json` 关闭且生成 `queue_jan_storage29.json` |
| 名单外 154 个后续版本 | `bridge_read29.py --follow` | bridgeRead29a | [分块记录](results/bridge_read29.json)与[回读](results/bridge_read29_storage.json) |
| 名单外 3,869 页交叉复查 | `queue_review29.py --follow` | queueReview29a | `queue_review29_storage.json` 及逐页表 `private/tail3108/queue_review29.jsonl.gz` |

只在进程已退出、前置输入摘要符合原计划、没有完成签收且已排查错误时才考虑用原参数和新的日志名续跑。收到 403 或 429 时先停止该来源的访问并核对限制。已有完整回执的工作不再启动写入。只读复验可用 `python -B checkpoint_delivery29.py --feb`、`python -B archive_components29.py`、`python -B opening_roles29.py`。这些命令会经 SSH 回读已有文件。完整队列结束后，`python -B queue_review29.py` 可单独检查交叉表。跨期业务目录核对用 `python -B -m continuation.catalog`。

### 存储与差错追溯

- 两机根目录均为 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。原候选对应 `opening_checked29`、`opening_feb29`、`opening_roles29`。二月原块按完整分卷组放到 `feb_blocks29_*`，gpu04 计 205,521,947 字节，gpu05 计 261,101,735 字节，仅指这一轮各组文件。两机各存一份 `feb_control29`。候选外材料用 `queue_jan_review29`、`bridge_read29`、`queue_review29`。块索引指向分存的实体，不要求一机单独持有全部原文。
- 旧版一月补证表 `opening_jan29` 在两个没有缺口的层漏写零计数，签收后独立复算未通过。原记录和本地 `private/tail3108/initial_checkpoint29` 保留。改用显式写零并通过独立复算的 `opening_checked29`。一月旧的七个后台任务和 339 份尾部归档任务均已完成。
- 二月初版索引假定所有页号都落在当期卷的范围内。查出 81719834 越界后保留为无索引，不做替补。候选外原始队列使用 `exclusion3108/todo_safe.parquet`。一月补查首次读取 DuckDB 游标失败，改用 `fetchall()`，第二次生成的 1,329 个目标已逐字节重算。
- 诊断包首次送达 gpu04 后，接收端按路径分段排序，旧回读程序按完整字符串排序。目录与同前缀文件的相对顺序不同导致清单摘要不符。逐件回读 113 项内容差异为零，按接收端的 POSIX 路径排序后清单摘要也相符。[修正的复验入口](archive_components29.py)复用原签收并补齐 gpu05，[两机复验结果](results/opening_diagnostics29_storage.json)均通过。不要再用 `archive_diagnostics29.py --publish` 重发这批文件。
- 交接时先读[本次核验记录](OPENING_CHECKPOINT29.md)，再核对[重定向与待核项](results/opening_roles29.json)。业务目录、原请求、期初正文、完整历史和抽样资格分开记录。下方旧进度仅供复建。

### 本次回归检验

以下 115 项测试已在本机 Python 3.12 通过，日志为 `private/logs/openingTest29b.err`。双机签收、真实 SQL 结果核验及分层重算另见各自的记录。

```powershell
python -B -m unittest test_build_status29 test_queue_jan_targets29 test_opening_range29 test_checkpoint29 test_tail_ties29 test_jan_extra29 test_jan_owner_path29 test_jan_event_details29 test_frame_strata29 continuation.wiki.test_wiki continuation.finance.test_finance continuation.test_workflows test_candidate_merge29 test_jan_event_link29 test_opening_redirect29 test_queue_jan_evidence29 test_bridge_read29 test_queue_bridge29 test_queue_review29 test_opening_roles29
```

## 12 月 29 日 09 时 43 分，年度归档解码结束，一月补查进行中

**当前直接运行 `python -B jan_status29.py` 可看各步进度。** 工作目录为 `dataset/history`，用项目 Python 3.12，保留断言，不要加 `-O`。状态时间使用 UTC，以下时间为北京时间。状态中的最近 8、12、18、24 批估计只针对已知区间的剩余下载量，分母含距上一批的等待时间，未包含尾块、重试、身份裁决和正式发布。

### 已落地的证据

- 09 时 33 分，年度余下 339 份解码、61 个跨卷页复核均已完成，旧解码任务和复核任务不再续开。[期初投影](results/tail_projection3108.json)将尾卷及两个旧格式卷合并比对，共 1,299,174 页、1,299,253 条记录。60 页同秒并列，多出的 79 行保留。与原 60,064,336 个修订号比对未发现冲突。[双机回读](results/tail_projection29_storage.json)对应远端 `tail_projection29`，gpu04 有两张表，gpu05 同时存放逐页复核表。
- [历史窗口](results/tail_window3108.json)分开核验完整修订链、2024 年 12 月 1 日起的观察期和 2025 年 2 月 1 日起的业务期，均截至 2025 年 3 月 8 日零点前。61 个拆分页中，18 页通过完整历史检查，43 页仍有异常。按父修订关系可回放的页面在后两个范围分别为 43 和 55 页。进入本轮候选的三个拆分页都通过两个窗口的父链核验，保留早期异常。4848272 的 1 月 20 日同秒修订不得只按时间排序。
- [输入快照](results/candidate_inputs29.json)由 gpu04 只读提取。首轮查询触发 180 秒客户端超时，后续将各表按主键关联、按原群体选择复核字段，远端旧查询已退出。重试所得 195,312 对页号与修订号和本地缺口名单完全相同。[期初逐页初核](results/tail_frame29.json)再查字节数、时间、父修订、摘要及重定向。两个旧表没有提议时间与摘要的双名册对象先保留待核。三台账中的同页不得累加。[两机归档与原名册比对](results/tail_frame29_storage.json)记录所有候选的页号、修订、访问量、热度证据与分层字段一致。原表未改写。
- [初核表](results/tail_frame29.json)的 160,959 页为 160,960 个初步命中扣除上述两页，再加单独快照 31067464。其余 34,353 页中，30,997 页进入一月队列，1,987 页一月修订不同、507 页一月无记录、615 页缺期初行、192 页重定向、45 页正文缺失且长度不符、7 页同秒并列、1 页年度修订号不符、2 页待补复核字段。另有 3,869 个身份待核页在候选表之外，禁止混入分母。五项口径需分别报告，包括来源下载、正文校验、签收、按原候选补证、正式抽样资格。

### 后台队列

先查 `Get-CimInstance Win32_Process` 的进程号、启动时间与命令行，比较进展文件、签收和 `private/logs` 的同名 .out 与 .err。PID 仅代表启动时记录。只在对应写入者已退出、故障已查清后用原参数和新日志名续跑。各入口用不同本机文件锁。恢复上游时应先让已存在的签收索引恢复完整，再恢复依赖进程。冲突文件原样保留，禁止删除或覆盖。

| 启动命令 | 启动 PID 和日志前缀 | 完成信号 |
|---|---|---|
| `python -B -u jan_download29.py --run` | 66648 · janDownload29a | [下载](results/jan_download29_progress.json) 403 批，含 26,196 个目标块。服务端拒绝或限速时停止检查 |
| `python -B -u jan_verify29.py --follow` | 22036 · janVerify29a | [逐块验证](results/jan_verification29_progress.json)所有目标均有明确结论，检查失败原因。45 分钟无新增会退出 |
| `python -B -u jan_publish29.py --follow` | 29652 · janPublish29a | [远端签收](results/jan_storage29_progress.json)按分区各自记录，gpu04 为 122 批，gpu05 为 281 批。单机一小时无新增会退出 |
| `python -B -u jan_reconcile29.py --follow` | 29716 · janReconcile29a | [原候选对账](results/jan_reconcile29_progress.json)检查下载索引、逐页行与远端回执，每 45 秒更新。连续 90 分钟无进展会退出。全部核对后生成 `results/jan_reconcile29.json` |
| `python -B -u tail_frame_store29.py --follow` | 67680 · janJoint29a | 等待前一步完成，最多 24 小时。将最终增量表与凭据存入两端 `jan_joint29`，重验两机各批文件及摘要，再对原名册逐页关联。成功后生成 `results/jan_joint29_storage.json` |

两台机器共用根目录 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。预备表和代码在 `tail_frame29`，一月原块及对应索引、核验行分布在 `jan_repair29/j29_XXXX`。本地证据在 `private/tail3108`，含 `projection`、`candidate_inputs29.json.gz`、`tail_frame29.jsonl.gz` 和 `recovery29`。先导 9 页和旧格式卷待查 41 页均已在 30,997 页内。合并时只替换同一页同一版本的待查状态，不能把重复校验次数算成新增页数。

[试读](results/jan_ranges_trial3108.json)在三处连续窗口比较 24 个压缩块，合并传输后逐块字节相同。实测传输用时从 10.015 秒降至 6.953 秒，读取量从约 2.97 MB 增至 17.25 MB。[固定读取计划](results/jan_ranges3108.json)复用 31 块，以每次请求约 2 MiB 的代价和每段 32 MiB 上限制定 2,467 次读取。已知区间 14.91 GB，另有四处文件尾部，保留目标块约 2.68 GB 加尾部。网络吞吐变化大，不能直接外推试读加速比。核验覆盖索引、选定压缩块、版本内容及对应元数据，未核全卷 XML 摘要。

### 一月补查的历史归属核验

**原候选中的修订可读，不保证该页在所有历史事件中的归属一致。** [双名册检查](results/tail_two_rosters29.json)覆盖 33 页。两个初核缺提议字段的页号 3716627、42803072 在两期名册、一月修订摘要、年度历史正文和按修订号反查的月度事件中均有相符证据。历史恢复事件仍保留。进入一月补查的另 30 页里，27 页的月度修订事件归属其他页号，3 页同页但当时标题或命名空间不同。还有一个初核正文相符的页号也有名称或命名空间变化。不能统一忽略缺少的字段，也不能把同批一月导出的修订索引和正文看作独立来源。

另有两项单写入进程。两者均为独立核验，既不修改固定分母，也不将任一项通过数视为新增样本量。

- `python -B -u jan_ownership29.py`，启动 PID 38840，日志 janOwnership29a。[按修订发生月份查事件](results/jan_ownership29_progress.json)，逐月验本地摘要，单线程查找，先按修订号关联以免漏掉页号不同的事件。覆盖 146 个月份、30,997 个目标。原始字段不完整与值冲突需要再区分，详细结论以后一步为准。完成后保存 `results/jan_ownership29.json`。
- `python -B -u jan_event_link29.py --follow`，启动 PID 69304，日志 janEventLink29a。[关联已签收正文与月度证据](results/jan_event_link29_progress.json)，每分钟核对两边都有证据的对象，最多等待 24 小时。逐页比较页号、修订号、父修订、时间、长度、内容摘要和标题。不同页号优先追查身份关系，不能直接推断发生了错误。保留原候选初核与事件核验的交叉表。两路输入齐全后写出 `results/jan_event_link29.json`，归档到双机 `jan_event_link29` 并回读为 `results/jan_event_link29_storage.json`。

上述月度事件来自 Wikimedia 另一种历史数据产品，包含回溯信息。事件时间与导出时间分开记录，发生在期初之后的证据不能用来筛选样本。后续先对照两机签收和身份异议清单，追查页号迁移、删除与恢复，复核重定向和热度分层，再决定抽样资格。严禁用可读页替换缺失页。

### 业务 SQL 并行策略

历史建设占用下载、磁盘和大表核验时，业务查询走本机独立小表和单线程，保持既有请求、时点、用户、权限与缓存回放输入不变。若资源持续冲突，优先保障正文补查。新增能力和原请求实际使用的查询数分别记账。

[原工作负载离线复核](results/close_workload_v14.json)覆盖 50,101 条请求、57,477 次调用和 11 个规模点。复算了全部财报调用和实际按榜续查，其余百科查询核已有回执、绑定、时点和摘要。109 份目录查询中原请求使用 74 份。新增[财报跨期留榜查询](continuation/finance/README.md)依赖首步输出的公司与原件号，独立核对所有 1,137 个适用上下文，51 个拒绝，1,086 个获权。[两机签收](results/continuation_finance_storage.json)对应 `continuation_finance29`。此项尚未并入旧版业务目录或回放。没有把缺少后期可读申报的公司判为出榜。

已用项目 Python 运行 `python -B -m unittest test_jan_event_link29 test_candidate_merge29 test_jan_repair_verify test_jan_repair_store continuation.finance.test_finance test_tail_projection test_tail_window_audit test_close_workload`，65 项通过。后续按同一口径重验，不从中间进度推断正式样本或缓存效果。

## 2026 年 12 月 29 日，年度归档余量和期初证据

第 3,108 包已在 12 月 28 日 22 时 01 分 19 秒通过[完整检查点](results/history_checkpoint3108.json)。第 2,485 至 3,108 包的 26 批、78 份存储回执和检查点摘要均已复核。旧五进程正常收尾，无待重启批次。末批候选 6,945,523 页，正文核实 6,750,211 页，缺 195,312 页。固定历史身份未决 1,794 页，全量待审 3,869 页。旧报表中的 3,108 指常规卷数，另两个旧格式卷此前只登记了路由。

### 后台入口

以下 PID 只记录启动信息。恢复前检查实际命令行、日志、文件新鲜度和远端签收。所有命令均在 `dataset/history` 下运行，使用开启断言的项目 Python，不向旧队列追加编号。

| 任务及单一写入程序 | 启动 PID | 本地日志前缀及进度 |
|---|---:|---|
| `tail_acquire.py --run` | 50352 | `private/logs/tailAcquire29a` 和 [原件摘要](results/tail_acquisition_progress.json)，08 时 57 分 26 秒 339 件全部验完，已退出 |
| `tail_stage.py --pilot` | 3052 | `private/logs/tailStage29a`，4 份签收后已退出 |
| `tail_stage.py --run` | 19952 | `private/logs/tailStage29b` 和 [解码回执](results/tail_stage_progress.json)，全量 339 含已验 4 份 |
| `tail_review.py --follow` | 64184 | `private/logs/tailReview29a` 和 [期初对照与跨卷核验](results/tail_review3108.json) |
| `tail_index.py --fetch` | 62004 | `private/logs/tailIndex29a`，1 月 23 日快照的 68 份分卷索引均经 SHA-1 核对，已退出 |

远端根目录仍是 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。保留已签收的控制程序，分机依据见[分配清单](results/tail_placement3108.json)。按 `tail29_001` 至 `tail29_339` 访问 `inputs`、`shards` 和 `decoder_receipts`，每卷独立加锁、低优先级运行。首次推送前检查磁盘、内存、CPU 和源码摘要。本轮 gpu04 上限 7 个、gpu05 上限 11 个单线程解码进程。日志名带任务号，成功后对原件、索引、正文块、期初文件及统计签收回读。只有未来修订的分片允许没有期初行。

本机进度卡住时先核对原件下载、`private/tail29/*.proof`、对应的服务器日志和清单。若调度器已退出，检查错误后用同一入口续跑，保留已验证文件。远端进程未退出时按锁等候。存在无签收的残留目录则单列处理，不删除、不覆盖、不继续假定成功。启动前应确认没有同一队列写入者，使用新的日志名。复核器在半小时无新增回执时会退出，此时应先排查解码。

可用 `python -B tail_status.py` 只读核对进度、签收摘要、每台机器近十分钟解码回执数与待处理数。12 月 29 日 08 时 58 分 16 秒已解码并核对 151 份。对照 30,912 个缺口，同修订且可读无重定向指令 30,790 页、重定向 37 页、无行 78 页、不可读 7 页。25 个已核对的跨卷页面全部有至少一个历史版本不可读，12 个出现父修订时间较晚，8 个出现分叉、2 个出现环，各类可重叠。需要逐项区分来源隐藏、内容校验和身份异常。以上只是一轮中途记录。

### 核验含义

1. [路由](results/tail_routes3108.json)按 3,449 件年度归档减 3,110 件已登记原件得到 339 件，共 7,421,785,035 字节。25 份独立卷、58 个交叠主卷、256 个修订分片，共 84 组。涉及 61 个拆分页号，其中 4848272 关联已签收的 p06。每份分片按实际页号、修订、父修订与时间核查，主卷对照剔除所有拆分页，防止重复计数。同秒并列全部保留。
2. [候选差集](results/tail_routes3108.json)将原 195,312 页分为独立卷 542、交叠主卷内 155,526、p06 上另 1 个拆分页，以及其他 39,243 页。前 156,069 是最多可能触及的缺口，另能触及全量身份待核队列 8 页。独立卷的[投影](results/tail_independent3108.json)得到 540 个同修订可读且无重定向指令的候选及 2 个重定向。需要再核对长度、时刻、事件、归属、去重及存续，才能更新总体。
3. [旧格式分卷复算](results/tail_legacy3108.json)用 gpu05 重新解压、核对两个 SQLite 库中的期初正文，和本机 501,428 条修订记录独立取期初最大时间的输出逐字节一致。共 79,655 个期初页号。在 5,796 个候选中，5,732 个与 gpu04 候选表的页号、修订及长度吻合，原文摘要可核且无重定向指令。另有 19 个重定向、44 个无行和 1 个正文不可读。仍与旧总体分开。
4. [拆分页 4848272](results/tail_split3108/4848272.json)有 48,053 个不同修订，一条跨片父子边，无冲突或断链，主卷中无截点前记录。期初修订 1273142803 与候选相同。[两份 XML 的独立核验](results/tail_diagnosis4848272.json)发现 47 条源隐藏、41 条长度或摘要不一致。34 条转换为 CRLF 后同时吻合，6 条仍无法解释，另 1 条仅差一个字节且摘要一致。未修补。异常均早于 2024 年 12 月，12 月至次年 1 月 1,711 条、实验期 955 条均可读。此例只说明该页在这段时间内的可读性。
5. [一月名册核对](results/tail_january3108.json)覆盖其他 39,243 个缺口。普通卷 33,446 页、旧格式 5,796 页，另有已从较早快照找回正文的[区间外页号 31067464](results/historical_exception.json)。36,335 个同修订的名册记录包含已找到的正文，不能作为新增覆盖。不同修订和无记录的对象保留，不换页。2 月及以后发生的事件只能用于事后核验。

旧投影、独立分卷、逐页诊断、未决队列均分开保存。所有观察均未进行百万页抽样。下载、完成解码、读回投影、候选修订相符、具备全历史证据五项进度须分别报告。

### 一月批次的时点和补证

[1 月修订和移动事件追查](results/tail_title_events3108.json)已解释 425 个页面表无法直接佐证的标题。425 条修订都能按页号、修订号、父修订、时刻和长度唯一对应到有摘要的事件。424 条标题直接相符。页号 61044317 在 1 月 23 日 15 时 04 分 19 秒产生修订 1271325626，一秒后移动到索引中的新标题，原始修订与移动记录位于事件源第 5,362,846 和 5,362,857 行。用 `python -B tail_title_events.py --check` 可复算。标题依据不能替代原文比对。当前只读取并核验了这批 30,997 条目标中的首卷 9 页，尚有 30,988 页需读取正文。

**1 月 23 日代表导出批次，不能据此认定所有表和正文在同一时刻可见。** [时间核查](results/tail_clock3108.json)显示页面表的导出尾注为 1 月 23 日 13 时 51 分 21 秒。按文件内的时间字段直接比较，标题未获同修订页面表旁证的 425 条修订均晚于尾注，其中 414 个页号在页面表中为其他修订，11 个页号未出现，最晚修订在 1 月 25 日。另 30,572 个匹配项均未超过尾注。这一现象与分批导出相符，仍须查验原始时刻和修订，不能据此回填更早日期。

- [净待查名单](results/tail_recovery3108.json)对 39,243 个候选逐页分组。旧卷已有可读正文 5,732 页、单独快照 1 页、重定向待核 19 页、一月修订不同 1,987 页、一月缺记录 507 页、同修订可查 30,997 页。后一组含普通卷 30,956 页和旧卷 41 页；名单不含期后事件。
- [多流索引](results/tail_index3108.json)共定位 26,196 个不同压缩块，已知范围共 2,684,984,831 字节，4 个末块需核实文件末尾。30,380 个名称直接相同，192 个原始差异经单次 XML 实体解码全部吻合，另 425 个没有同修订参考名。保留索引原始值和对照值。未经标题、修订号、父修订、时间、正文及摘要检查，定位不能计为正文恢复。
- [第一分卷的 9 页](results/tail_snapshot_first3108.json)全数取回并核对，实际读取 7 个原始块共 6,610,735 字节。暂未整卷验摘要，也未核全修订链。初次运行未先加载项目依赖路径，已调整导入顺序，使用 `tailSnapshot29b` 日志的完整重跑。下一次优先复用既有块，同一块只取一次。对暂时无同修订参考名的候选保留缺证原因。
- 归档路由、独立卷证据及待查名单见[双机签收](results/tail_baseline3108_storage.json)，远端两机 `tail_baseline3108` 分别新增 31 和 46 件。索引沿用 gpu04 的 26 份签收，gpu05 的 `tail_snapshot3108` 新增其余 42 份及初次取回的正文块。[索引和正文签收](results/tail_snapshot3108_storage.json)已复核。
- 复核入口为 `tail_legacy.py`、`tail_january.py --check`、`tail_recovery.py --check`、`tail_index.py --match`、`tail_snapshot.py`、`tail_clock.py`、`tail_baseline.py` 和 `tail_snapshot_store.py`。从 `dataset/history` 下以项目 Python 执行。末两项会只读核对已签收远端资料，其他入口使用本机已有凭证和原件。

## 第 2,485～3,108 包的增量建设

**截至第 2,484 包的旧队列已于 2026 年 12 月 28 日北京时间 17:18:30 完成[独立复核](results/history_checkpoint2484.json)，旧五进程正常退出。** 新队列于 18:43:57 启动，首批于 18:53:51 完成[双机签收](results/xml2508_months18_storage.json)，[独立投影检查](results/mergeaudit2508.json)已核对新增 66,433 个期初页号。投影新增数和抽样总体中核实正文的增量分别统计。

第 2,508 包于 19:00:34 通过[独立复核](results/history_checkpoint2508.json)。核实正文新增 21,311 页，[总体变动](results/guarddelta2508.json)另剔除 27 个原未覆盖页号，其中重定向 21 个、修订或长度问题 5 个、其他待核 1 个。此前已核实页面全部保留。[历史存续核对](results/lifecross2508.json)显示全量复核队列新增 6 个，固定名单未决仍为 1,794 个。

[启动记录](results/queue_start3108.json)固定 26 份批表、程序、前序证据及启动时的进程信息。下列进程从已关闭的 2,484 包继续，不能与原队列同时启动。恢复时应按新日志、签收和当前命令行判断进程是否仍在运行，不能单凭 PID 启动第二个写入者。

| 进程及参数 | 初始 PID | private/logs 下的日志前缀 |
|---|---:|---|
| `continue_ranges.py --after2484 --follow` | 45364 | resume3108a28 |
| `audit_body_queue.py --after2484 --inherit2484 --follow` | 29176 | queue3108a28 |
| `follow_coverage.py --after2484` | 11856 | check3108a28 |
| `follow_opening_checks.py --after2484` | 58832 | opening3108a28 |
| `follow_release_checks_after2484.py --after2484 --follow` | 44168 | release3108a28 |

1. [路由](results/route_coverage2484.json)按期初正文缺口取 624 份互斥归档。每批 24 包，[分机表](results/placement_2485_3108.json)在 gpu04 放 8 包、gpu05 放 16 包。20.399 GB 为新增压缩原件的总量，解码和索引另计。全程保留本机 230 GB 空间保护。全站抽样许可没有开启。
2. `ranges_*_progress.json` 记录解码证明。`body_queue3108.json` 的累计验证数含继承部分。当前批次必须完成本机修订查重、远端合并和三份签收，再由独立进程核验期初记录、身份和覆盖。新计时字段将本机查重与后续远端合并分开。第 2,508 包与上次签收之间有计划衔接空档，不能用两次签收的自然时间差代表批处理耗时。
3. 取最新的 `history_checkpoint*.json` 与同编号 `review_status*.json` 复核正文和争议数。若需要在新日志续接，保留原日志，在该轮独立核验器加 `--resume-log` 和新的文件名。不能重写第 2,484 包的继承回执。可用 `python -B -X utf8 -m unittest test_route_after2484 test_queue3108 test_monitors3108` 离线验证本轮边界。
4. [期初缺口分解](results/coverage_risk2484.json)按已核准的候选总体计算。新增归档与 234,162 个缺口相交，真实增量待逐包核验。其余缺口涉及跨卷区间 155,526 个、[独立尾包](results/independent_after3108.json) 542 个、已处理区间无期初 XML 行 38,887 个、区间之外 1 个。缺少期初记录不能据此认定页面已删除。需保留争议和缺测信息，不能用可读页面替换既定抽样对象。

## 第 1,909～2,484 包与远端合并

**新队列的五个跟踪进程已于 2026 年 12 月 28 日北京时间 11:24:23 启动，当前等待旧队列衔接。** [启动核验](results/queue_start2484.json)记录了命令、进程、源代码、24 份批表和基准证据。已核对 576 个文件名、摘要、任务号、分机与前序互斥。新监控中的累计数含上一队列已签收部分，不能把它当成新队列完成量。原五进程仍负责截至第 1,908 包的工作，不能重复启动。

| 进程及参数 | 首次 PID | private/logs 下的日志名 |
|---|---:|---|
| `continue_ranges.py --after1908 --follow` | 25212 | resume2484a28 |
| `audit_body_queue.py --after1908 --inherit1908 --follow` | 24316 | queue2484a28 |
| `follow_coverage.py --after1908` | 24064 | check2484a28 |
| `follow_opening_checks.py --after1908` | 25372 | opening2484a28 |
| `follow_release_checks_after1908.py --after1908 --follow` | 57556 | release2484a28 |

使用本机 Python 3.12，参数为 `-B -u -X utf8`，断言须启用。先看 PID 对应的实际命令、各自 .out/.err 和签收记录。仅在进程已退出且排除故障后按需续接，保留旧日志，发布复核依赖调度日志的时间字段。旧队列末批有解码进度后才准备新队列输入，收到第 1,908 包全部三份存储回执才放行解码。超过三批未复核则等待独立检查。旧新队列衔接允许等待 48 小时，磁盘余量检查不变。

[选包](results/route_coverage1428.json)依据第 1,428 包临时联合清单，排除前序已分配文件和跨卷区间，未按热度、任务或缓存结果抽取。576 包的原件共 33.91 GB，区间涉及 877,854 个当时的正文缺口，未与当时争议页号相交。不能据此承诺可补齐的正文页数。[放置计划](results/placement_1909_2484.json)分给 gpu04 共 192 包、7.62 GB，gpu05 共 384 包、26.29 GB。原件之外的存储按各批签收后实测。余下 [649 个独立归档](results/independent_after2484.json)尚未编号，其中 2 个当时无交集。另有 58 个交叠区间和 256 个修订分片需处理，不能直接并入不相交批次。

**正式合并从 1,909～1,932 包起生效。** [本地协调器](remote_merge.py)核对各分卷签收、TSV 摘要与修订台账，发送 24 份新增压缩 TSV、旧同秒并列记录及校验参数。[gpu04 合并程序](remote_merge_node.py)重验上期快照、输入和页号范围，检查旧新修订号、同秒并列及分类，落盘后分四组逐行比较。完成后只追加不可覆盖的签收件。gpu04 保留全量期初表，两机各签收一份目录。三份回执全部具备才可继续。保留本机旧表、原件、TSV 和台账。新队列不再逐批在本机写完整期初表。下载器命中有官方摘要的原件时，一次完整读取同时用于验证与元数据核对。

[第 1,428 包写入验证](results/remote_merge_shadow1428.json)在独立目录完成。新增 623,516 个页号，26 页含同秒并列，重新生成的 46,262,863 行、11 列和原表逐项一致。Parquet 编码不同，字节摘要也不同。新传输 23,379,210 字节，原文件 1,574,003,454 字节，减少 98.51%。首次试写耗时 290.83 秒，其中本机准备 202.86 秒，服务器 86.88 秒。相同输入复查未重复写入。原[第 1,428 包从最后解码到三签](results/receipt_timing1428.json)为 492.10 秒。试写多了旧表对照，少了后加的台账复核与双机目录签收。台账随后独立验证了旧 45,642,603 和新增 623,550 条修订。正式加速比待首批及后续连续批次确认。

首次正式核验应查 remote_merge1932、xml1932_months18_storage、mergeaudit1932、review_status1932、history_checkpoint1932。只使用已存在的完整签收，不能用影子结果代替。传输和计算时长分别统计，新增的时序文件还保留重试派发和确认时刻。

## 第 1,404 包的核验恢复记录

北京时间 10:53:24 第 1,404 包三份存储签收齐备。10:54:12 期初身份复核在 refresh1404 的 SSH 连接异常返回 4294967295，10:54:53 继承核对在 mergeaudit1404 的旧行比较断言失败。两条跟踪进程均已自行退出，原始日志保留在 private/logs/check1908a28.err 和 opening1908a28.err。未终止其他进程或删除历史文件。

在相同的 gpu04 期初表上先复算旧行是否缺失以及各列差异，再分段对全部 11 列执行 EXCEPT ALL。45,027,884 条继承记录均一致。复算含 9 GB 和 18 GB 两种内存限制下的原比较，未稳定重现异常。18 GB 下整表单条 EXCEPT ALL 超出内存，分四段比较通过。不能据此认定首次失败的根因是内存限制。

从第 1,404 包起，[执行器](run_evidence.py)仅对 refresh 和 mergeaudit 两项核验使用 24 GB 上限及禁用临时落盘的独立连接，在两份报告 inputs.connection 中留痕。没有更改校验 SQL 或放宽断言。[连接重试](run_held.py)同时识别 Windows 客户端 4294967295，服务端退出码 1 仍立即停止。10:58:35 从已验证回执恢复 follow_coverage.py（20484，check1908b28），10:58:37 恢复 follow_opening_checks.py（46828，opening1908b28），均使用 --after1332 --follow。原调度器、队列检查和发布复核继续工作。独立复核进程按启动时的源码记录散列，恢复后的实际连接参数见 [refresh1404](results/refresh1404.json) 和 [mergeaudit1404](results/mergeaudit1404.json)。

两项核验于 10:59:09 和 10:59:10 通过。新增 611,463 条期初记录，全表共 45,639,347 条。全部命名空间的期初记录、候选正文页和正式抽样是三个不同范围。继续看 [最新联合清单](results/review_status.json)、独立复核回执和进程的实际命令行。首次异常原因仍待追溯，后续若重现须先保留失败现场进行逐列复核。

## 第 1,333～1,908 包接续，2026 年 12 月 28 日

**当前固定队列的上限是第 1,908 包。** [上一队列的完整签收](results/history_checkpoint1332.json)在北京时间 02 时 56 分完成。开工复查确认旧五进程与两机解码均已退出，五份错误日志为空。[第 1,332 包联合清单](results/review_status1332.json)中 6,949,607 页已有 4,406,045 页核对正文，2,543,562 页尚未覆盖。固定追查的 2,348 个页号中有 1,801 个仍未解决，各类待核记录合计 3,032。两项数字口径不同。本轮继续补证，不抽样、不换页。

[选包记录](results/route_coverage1332.json)冻结了 24 批、每批 24 个互不重叠的新归档。各批先按正文缺口数选 12 个，再按待核记录数选 8 个，最后按剩下的页号区间系统选 4 个。不读热度、工作负载或缓存结果。所选区间共涉及 1,245,096 个正文缺口和 185 条待核记录，均为区间交集计数，不保证能找到有效正文或解决争议。路由排除已有的 1,334 份归档和需另行拼接的跨卷修订。

10 时 17 分的[整目录盘点](results/storage_before1908.json)为 gpu04 的 369.21 GB 与 gpu05 的 208.28 GB，合计 577.49 GB。两侧文件系统分别还有约 6.1 与 6.2 TiB，本机 Q 盘暂存区所在卷约余 448.79 GB。项目总量上限已经取消。[分机清单](results/placement_1333_1908.json)按已用字节和本轮待传原件逐包分配，每批每机 8 至 16 包。gpu04 分到 192 包、8,136,371,359 字节，gpu05 分到 384 包、29,098,440,393 字节。这些数字仅含压缩原件。正文、索引和证据表按后续实测另计。

在 `dataset/history` 使用本机 Python 3.12，参数为 `-B -u -X utf8`，保留断言。下表为北京时间 10 时 19 分 22 秒首次启动信息。每个进程的 `.out` 和 `.err` 都在 `private/logs`。核对实际命令行、日志和最近回执后再判断是否需恢复，不能凭 PID 重启。首次选包和固定路由依次使用 `storage_budget.py --whole-root --save before1908`、`route_coverage.py --after1332`、`placement1908.py` 和 `continue_ranges.py --after1332`，续跑无需重做。

| 程序及参数 | 启动 PID | 日志名 |
|---|---:|---|
| `continue_ranges.py --after1332 --follow` | 45396 | resume1908a28 |
| `follow_coverage.py --after1332` | 39744 | check1908a28 |
| `follow_opening_checks.py --after1332` | 12640 | opening1908a28 |
| `audit_body_queue.py --after1332 --inherit1332 --follow` | 31812 | queue1908a28 |
| `follow_release_checks_after1332.py --after1332 --follow` | 1832 | release1908a28 |

[首批双机输入复验](results/queue_launch1908.json)于 10 时 27 分 22 秒通过。将本机固定的 24 组文件名、分机和官方 SHA-256 与上传回执、分卷元数据逐一核对，再在各自的 `agent_trace_dataset` 根目录下通过标准输入交给 `nice -n 17 sha256sum --check --quiet -` 重读。gpu04 的 8 个压缩包及 8 份元数据、gpu05 的 16 个压缩包及 16 份元数据全部匹配。该回执固定本轮 24 份计划的摘要，远端核验仅涉及首批压缩原件和元数据。

[首批解码](results/ranges_1333_1356_progress.json)于 10 时 29 分 22 秒通过 24 份回执，失败 0 份。调度至最后一份解码回执共 313.214 秒，位于[上一队列 12 批](results/receipt_timing1332.json)的 300.392～322.048 秒范围内。首批读取的 12,030,042 条历史修订包括截止后 650,088 条、缺少可验证正文 16,803 条、长度或摘要不符 10,797 条、空正文 15,409 条，以及通过正文核验的非空修订 11,336,945 条。质量异常保留标记，不能凭分卷成功把这些修订算作已核正文页。

[首批独立复核](results/history_checkpoint1356.json)于 10 时 40 分 55 秒完成。第 1,356 包的[联合清单](results/review_status1356.json)中，6,949,498 个候选有 4,470,623 页已核正文（64.33%），净增 64,578 页。固定争议仍为 1,801 个，全部待复核记录为 3,054 条，增加 22 条。按[当前分层名额预估](results/sample_coverage1356.json)，均匀抽取百万页仍可能有约 356,701 页缺少已核正文，未抽样。此时两机实占合计 594.70 GB，含同期构建、下一批及预取文件，不能用差额估算首批落盘量。第 1,357～1,380 包已在 10 时 33 分 47 秒自动接续，后续进度以动态清单为准。

- 首批一次性加速于 10 时 21 分 11 秒启动 `bridge_sources.py --after1332`，PID 12572，日志 `serial1333tail`。主进程正序完成 1,333～1,347 共 15 包。辅助进程从末尾逆序下载 1,356～1,348 共 9 包，暂存到独立目录，并在下载前与提交前确认至少隔开两个未开始的前序包。校验官方 SHA-256 后只在目标不存在时提交。辅助进程于 10 时 23 分 18 秒正常退出，无需补开。主进程逐件重验，解码子进程等待辅助锁释放后于 10 时 24 分 09 秒开始双机调度和下一批双路预取。原件暂存数量不等于双机签收或正文覆盖。
- 每批由上一批三份签收记录放行，独立核验如落后 3 批，调度器等对应的 `history_checkpoint包号.json`，最多等待 12 小时。至多提前暂存下一批原件。保留本机下载前 230 GB、调度前每台服务器 1 TB 的文件系统空闲检查及低优先级 CPU 解码。分卷核验[继承已完成的 1,332 包](results/body_queue1332.json)，仅对新增原件重复计算摘要。参照[分卷进度](results/body_queue1908.json)、[联合清单](results/review_status.json)、各批次独立复核文件分别判断解码、正文和身份、两机存储是否已通过。
- 首批签收与上一批间隔包含队列空闲时间。分析持续速度时从第 1,380 包的相邻签收间隔开始，首批可另读调度至解码回执的耗时。计时核验依赖 `resume1908a28.out` 原日志，恢复时须保留原件，使用新日志并把两段调度记录一并纳入核验。不得覆盖旧回执、清理原件或自动抽样。

## 已完成的第 1,045～1,332 包，2026 年 12 月 28 日

**双机共同持有业务数据，取消项目总量上限。** 旧版 700 GB 工作目标、750 GB 验收线和由此提出的压缩或退役安排已停止适用。保留原始归档、证据和可查询副本，按实际负载与可用磁盘调整后续分机。使用 `python -B storage_budget.py --whole-root` 对两机整个目录去重盘点。每机仍保留文件系统安全余量。第 1,044 包及以前的监控继续按启动时口径记录旧容量字段，不据此清理或停止调度。

[第 876 包的选包依据](results/route_coverage876.json)已排除所有已签收和预留到 1,044 的原件，保持每批 12 份优先补正文、8 份优先补争议证据、4 份按页号区间系统选取。12 批原件共 20,817,391,927 字节。文件区间涉及 900,329 个当时未覆盖的候选、100 条待复核记录，尚不能推断新增合格页数。[分机依据](results/placement_1045_1332.json)以[两机实测](results/storage_before1332.json)加尚未签收的旧原件字节为起点，按体积由大到小分给预计占用较少者，每批每机 8～16 包。gpu04 承担 96 包，gpu05 承担 192 包。原件字节不含解码和索引。固定后按清单 host 读取，不改旧路由。

以下进程于北京时间 00 时 32 分启动。当前日志位于 `private/logs` 下，均为同名 .out 和 .err。先核对实际 PID、命令行、动态进度、最后一份回执与错误日志，禁止重复启动。仅当原运行者已退出并确认问题已处理时，从 dataset/history 下按原参数接续。计时复核须保留原调度日志。

| 程序及参数 | 启动 PID | 日志名 |
|---|---:|---|
| `continue_ranges.py --after1044 --follow` | 67108 | resume1332d28 |
| `follow_coverage.py --after1044` | 56132 | check1332d28 |
| `follow_opening_checks.py --after1044` | 61804 | opening1332d28 |
| `audit_body_queue.py --after1044 --inherit1044 --follow` | 13364 | queue1332d28 |
| `follow_release_checks_after1044.py --after1044 --follow` | 68108 | release1332d28 |

新调度器先等待第 1,021～1,044 包开始处理或签收，随后可预取下一批原件。第 1,045 包解码须等第 1,044 包目录签收。监控继承原签收记录，仅核新原件。[分卷进度](results/body_queue1332.json)可能因上游监控周期滞后，正文及身份以[最新联合清单](results/review_status.json)为准。每批独立核对两机实际落盘的正文、索引与目录，生成 history_checkpoint加包号的回执。新队列到第 1,332 包为止，未授权任何删除或自动抽样。下列段落均保留作历史记录。

### 第 924 包身份核验接续

已启动的旧进程在第 924 包延迟加载新模块时仍持有旧版运行参数，于 00 时 42 分退出，原日志 check1044d27.err 保留。确认旧 PID 49248 已退出且第 900 包联合清单完整后，00 时 43 分以同一命令 `follow_coverage.py --after900` 启动 PID 3756，日志 check1044d28.out 与 check1044d28.err。新进程只负责 924～1,044，不触发原件重取。主队列、合并检查、分卷审计与第 1,045 包后进程未中断。后续扩展需留意长期 Python 进程延迟导入的模块应兼容已加载的旧依赖。新调度器等待前一队列起算上限 12 小时，独立复核每批最多等 24 小时。若发生重试或并发打印拼行，先检查原始日志中的调度与核验时间行。

## 第 756 包后的切换

- 北京时间 21 时 40 分 59 秒，补充预取程序已自行结束。对照两个下载日志和预留清单，辅助程序依次交付第 780～770 包，共 11 份，主进程当时完成第 757～766 包，共 10 份，两组没有重叠。剩余 3 份由主进程接续。此处只计原件，服务器解码与入库另看后续回执。
- [第 756 包自动复核](results/history_checkpoint756.json)已经完成，原解码、期初核验及监控队列各自收尾。下一队列和第 1,044 包队列已在运行，切勿重复启动。以 `Get-CimInstance Win32_Process` 查实际命令行，核对相应日志与时间戳。进程号只反映初次启动。
- 在第 757～780 包的串行下载交接期，用 `bridge_sources.py`（启动时 PID 35236，日志 `private/logs/serial757tail.out`、同名 `.err`）补一路倒序预取。仅核对既有清单和官方 SHA-256，文件先写入独立目录，主任务前方留两个未开始的分卷。仅在 Windows 目标路径不存在时提交，主任务自己重验并补原件描述。交会、失败或已调度时退出，主任务可独立续跑。此一次性辅助程序不要再次启动。第 757 包及以后由新解码子进程自动读取[双路共享下载队列](extend_bodies.py)。先取大文件，空闲者继续取下一份，保留跨队列边界，仍按原路由及次序发布。该改动的持续提速尚未实测。
- 新启动的核验进程禁止丢弃断言，并同时校验期初文件和四项产物的签收清单摘要。[批次复核进程](follow_release_checks.py)启动时 PID 67788，命令为 `python -B -u -X utf8 follow_release_checks.py --follow`，日志 `private/logs/releasechecks756.out`、同名 `.err`。每 24 包等待已发布的合并、身份、历史交叉和抽样预览表，随后核对连续耗时、固定争议名单和两机占用，至 1,044 包结束。只读服务器，不重扫原件，不触发抽样或清理。查看 `results/history_checkpoint包号.json` 中的 `review_capacity`，若为真请核对[分项预算](RETENTION_750.md)。此复核独立于生产调度。中断后先核实进程退出，再用同样命令接续，已存在的回执仅验证。离线时间复核依赖三份原始调度日志的文件名及本机签收文件的写入时间，迁移前保留已签结果。

## 两机常驻 750 GB 与第 1,044 包接续

2026 年 12 月 27 日更新。当前采用[容量与调度记录](BALANCE_750.md)。两机总量按十进制 750 GB 验收。700 GB 是工作目标，均衡参考为两机各占 45%～55%。不为达到占比补写重复数据。用 `python -B storage_budget.py --require-budget` 按整个 agent_trace_dataset 测量。脚本只检查，不删除文件。两机合计超限或扫描发现路径消失会返回失败。分机占比单独报告，不中止建设。可另加 `--save` 和新字母数字标签记录，省略 `--require-budget` 则只统计本轮子目录。

第 901～1,044 包的[路由依据](results/route_coverage660.json)和[分机清单](results/placement_901_1044.json)已经固定。已有进程由同一路径的项目 Python 以 `-B -u -X utf8` 启动。先核对 PID、命令行和 private/logs 下同名日志。不要重复启动。

| 日志名 | 首次 PID | 命令参数 |
| --- | ---: | --- |
| resume1044d27 | 65140 | `continue_ranges.py --after900 --follow --idle-inputs` |
| check1044d27 | 49248 | `follow_coverage.py --after900` |
| opening1044d27 | 40852 | `follow_opening_checks.py --after900` |
| queue1044inherit27 | 67872 | `audit_body_queue.py --after900 --follow --inherit900` |

前 900 包沿用已有路由。后续从锁定的 host 字段读取，不根据页号或包号推断。新队列父进程在旧批回执齐备、下一批原件已下载且检查点尚未发布的空档，先处理 901～924 的输入。处理到第 877～900 包时进入正常预取。第 900 包签收前不得启动 901 的解码，联合清单仍按 24 包顺序推进。进度监控复用 body_queue900.json，记录其时间与摘要，并独立校验新增原件。核对 body_queue1044.json 的 inherited 字段，若旧队列未完成且其时间戳停滞，先检查原监控进程及日志。progress 里的 verified 只表示分卷回执齐备。

旧监视器 queue1044d27 的 PID 41428 经单独授权并核对命令、父进程、创建时刻和零写入后停止。它在首次重复扫描中读取约 10.51 GB，尚未写出报告。不要再次启动该旧监视器。两个先前队列的监视器仍负责各自范围。

解码并发每批读取 CPU 可用核数、短时负载和可用内存，两机按较小容量同时设置为 1、4、6 或 12。自 709 开始，后台进程在不跨队列的前提下提前上传已验证的下一批输入，每机一名上传者。启用增量修订号检查的本机标记为 `private/expansion/enable_revision_ledger_v1`。首轮缺少前批索引时回到全量查重，读取旧分卷前仍要核对原始摘要。若须单独重做全量核验，可在新的独立核验进程中设 `WM_REVISION_LEDGER=0`。同一批只允许一个写入者。

## 截至第 660 包的并行解码记录

保持下述队列单实例运行。[并行与容量记录](ACCELERATION.md)给出了本轮连接恢复经过。第 637～660 包的子进程已载入旧的长连接代码。后续新子进程使用短连接提交、轮询和核验，日志位于两机建设目录的 `decoder_receipts/p编号.log`。出现中断时先比对批次进度、远端工作进程、签收清单和本地 proof。缺少清单但目录或日志已存在时保留现场排查。须等对应原写入方退出并核实远端签收后再恢复回执，不要重复启动队列或复用以往的进程操作授权。

运行 `python -B space_projection.py` 可复核当时的 500 GB 历史基线，输入见[旧测算记录](results/space_projection636.json)。当前预算以上方 750 GB 为准。

## 第 636 包与 757～900 包接续

2026 年 12 月 27 日新增 [636 包复核](CHECKPOINT_636.md)及[六批接续清单](results/route_coverage612.json)。先看 [900 包队列](results/body_queue900.json)、[最新联合清单](results/review_status.json)和 private/logs 各进程的 out、err。第 637～756 包仍由 resume756d27、check756d27、queue756d27、openingchecks27 接管。新进程 resume900d27、check900d27、queue900d27、opening900d27 已启动，依次对应下面四条带 --after756 的后台命令。不要重复启动。检查沙箱外进程应在任务所在环境执行，不能仅凭沙箱内未找到进程认定已退出。

以第 612 包为基准，排除 613～756 已预留分卷，按原调度规则生成六批互斥清单。共 11,341,180,929 压缩字节，覆盖区间当时含 565,549 个待核候选、50 个队列页号。仅在前批进入最后一批处理后预取，前批签收后才允许解码，身份复核等上一份联合清单。清单是分卷处理顺序，不代表正式样本或正文核验数量。

```text
python -B route_coverage.py --after756
python -B continue_ranges.py --after756
python -B continue_ranges.py --after756 --follow
python -B follow_coverage.py --after756
python -B audit_body_queue.py --after756 --follow
python -B follow_opening_checks.py --after756
```

以上四个后台过程分别执行。接近第 756 包时确认新进程仍在等待或接续。若前批长期受阻导致等待超时，先定位失败批次，确认没有同范围写进程，再只恢复退出的部分。第 900 包之后尚未自动排程。

以下为历史证据复核顺序。在 dataset/history 用 Python 3.12 执行，前置条件为 612 与 636 包的联合清单、lifecross 及其依赖均已签收。原始索引扫描只读。分块索引及 XML 只按校验后版本使用，首次在 private/janblocks612 暂存并签收到 gpu04 的同名目录。已签收时先核对远端清单和本地发送回执，避免重复上传。

```text
python -B inspect_index_gaps.py 612
python -B run_evidence.py missingtrace missingtrace612 612
python -B run_evidence.py ownertrace ownertrace612 612
python -B trace_january_blocks.py
python -B run_evidence.py routegaps routegaps636 636
python -B inspect_index_gaps.py 636
python -B run_evidence.py gapreview gapreview636 636
python -B run_evidence.py gapfollow gapfollow636 636
python -B run_evidence.py blockaudit blockaudit636 636
python -B run_evidence.py gapcheck gapcheck636 636
python -B run_evidence.py audience audience612 612
python -B -m unittest test_queue900 test_incremental test_january_blocks
python -B -m unittest discover -s business -p "test_*.py"
python -B business/verify.py
python -B time_basis636.py
```

## 第 612 包合并恢复及后续批次

原任务在整库窗口计算时两次超过 DuckDB 的 210 MB 限制，后续重试又遇到跳板连接超时，分卷已写完，合并、联合核验和后批任务未完成。第一次增量尝试中，全量修订号去重仍要求一次分配 256 MiB，超过当时可用限额。现在 [body_checkpoint.py](body_checkpoint.py) 从第 612 包起复核上批快照、路由和固定事件分区摘要，保留无重叠的历史范围，仅为新增 24 包执行宽表窗口计算。

1. 全量修订号按哈希分 32 组逐组做精确去重，另核总行数。哈希仅用作分组，等值判断仍使用原修订号，包含同秒未被选为代表行的版本。新增页号按 8 组计算，DuckDB 单线程配置为 380 MB。合并结果核对时间上界、页数和同秒修订数之和。
2. [合并测试](test_incremental.py)在临时目录比较全量和增量构建，检查重复修订及时间边界。执行 `python -B test_incremental.py`。原批次已生成的证据文件不得覆盖。若已有临时文件，先核查所属进程及相应签收状态。
3. 本轮进程日志在 private/logs，resume612d27、check612d27 接续 612 包，resume756d27、check756d27 处理后续批次，queue756d27 巡检，openingchecks27 做追加核查。恢复脚本可能保留先前报错，应同时核对最新时间、进程和回执。原先 next612、follow612、next756、follow756 已退出。切勿给同一工作启动第二个写进程。
4. 第 588 包已签收而第 612 包中断时，先确认分卷 proof、已完成源文件和历史存储清单，再按需分别运行 `python continue_ranges.py --after468 --follow` 和 `python follow_coverage.py --after468`。已有完整存储回执的批次会跳过。后续批次使用下节的 --after612 命令。
5. `python follow_opening_checks.py` 只读取已签收的 612～756 包。每批先通过 [mergeaudit](node_mergeaudit.py) 在服务器逐列确认旧行，并按完整事件投影复核全部分类。联合核验通过后再核对操作日志和抽样配额。此任务不写成员表和主队列状态。若追加核验失败，保留原始证据并标注该批尚未通过追加复查。

## 固定第 588 包的复建入口

先核对 gpu04 和 gpu05 上的索引、审计日志及容量。使用 Python 3.12，在 dataset/history 目录下执行。已有签收目录按摘要复核。只读分卷索引程序会重新核对索引摘要。

```text
python -B run_evidence.py lifecross lifecross588 588
python -B run_evidence.py logowners logowners588 588
python -B run_evidence.py routegaps routegaps588 588
python -B inspect_index_gaps.py 588
python -B run_evidence.py gapowners gapowners588 588
python -B run_evidence.py gapstrict gapstrict588 588
python -B run_evidence.py revtransfer revtransfer588 588
python -B run_evidence.py ownerreview ownerreview588 588
python -B run_evidence.py gapreview gapreview588 588
python -B audit_sample_coverage.py 588
python -B run_evidence.py relations relations588 588
python -B run_evidence.py relationaudit relationaudit588 588
python -B -m unittest discover -s business -p "test_*.py"
python -B business/verify.py
```

## 第 564 包的历史归属、热度覆盖与滚动业务计算

使用 Python 3.12，在 dataset/history 下执行。前置条件为第 564 包联合清单、289 个月历史事件、2 月逐日计算和各组远端签收文件齐全。已有目录只复核回执及文件摘要。SSH 断开时先检查远端进程和签收文件，仍有写进程时不要重复启动。详细范围见[全队列核验](QUEUE_REVIEW_564.md)和[业务计算](business/ROLLING.md)。

```text
python run_evidence.py queuehistory queuehistory564 564
python run_evidence.py queueaudit queueaudit564 564
python run_evidence.py tipaudit tipaudit564 564
python run_evidence.py windowcalc windowcalc564 564
python run_evidence.py windowaudit windowaudit564 564
python -B -m unittest discover -s business -p "test_*.py"
python -B business/verify.py
```

其中 revtransfer、ownerreview 和 gapreview 还需要已通过的第 612 包合并核验。后续可对已发布清单执行 `python -B run_evidence.py gapreview gapreview612 612`，将两个 612 一并换为实际包号。此操作追踪第 588 包发现的分歧是否仍在当前候选内，不替代对后续新增缺项的全量排查。

## 第 613～756 包和 2 月 SQL 核验

先对照[联合清单](results/review_status.json)、[分卷回执](results/body_queue756.json)、private/logs 的 next612、follow612、queue612、next756、follow756、queue756 及进程状态。下列命令是复建顺序，已有写进程时不要重复启动。

1. `python route_coverage.py --after612` 基于第 540 包清单并排除第 541～612 包预留范围。[144 个分卷](results/route_coverage540.json)压缩字节合计 10,777,225,060，区间涉及 506,725 个待核候选和 115 个复核页号，不能视为新增正文数。`python continue_ranges.py --after612` 校验六批清单。
2. `python continue_ranges.py --after612 --follow` 等待第 589～612 包开始处理再预取，前批存储验收后再解码。`python audit_body_queue.py --after612 --follow` 巡检回执。`python follow_coverage.py --after612` 等待第 612 包联合清单后接续核验。首次全量核验可耗时数分钟。断连后先查远端进程、分卷签收文件及本地 proof。已签收但回执丢失时用 `python resume_body_jobs.py --recover 560` 这样的单包恢复命令，核对[恢复记录](results/p560_reattached.json)及下一轮巡检。不得按旧错误记录直接重新解码。
3. `python stage_calendar.py` 核对日历和本地来源并补齐 gpu04 缺少的日分区，签收见 [97 天清单](results/calendar_days.json)。在 dataset/history 下依次对 febdays、febversions、febreplay、febaudit 运行 `python run_evidence.py febdays febdays540 540` 的对应命令，第二个参数为名称加 540。使用固定来源和已有回执，勿覆盖已发布产物。[核验报告](business/DEPENDENCIES.md)列出范围及限制。
4. Python 3.12 下依次执行 `python -B business/test_versions.py`、`python -B business/test_rules.py`、`python -B business/test_extended.py` 和 `python -B business/verify.py`。

## 第 469～612 包

先查 [核准统计](results/review_status.json)、[双机分卷状态](results/body_queue612.json)、private/logs 中的 next468、follow468、next612、queue612、follow612 及本机与远端进程。不要给同一项工作启动第二个写进程。第 445 包曾中断，已从[远端成品回执](results/p445_reattached.json)恢复。本批进度表可能保留旧失败，交叉核对 body_queue612 的 recovered 和 open_errors。

1. `python route_coverage.py --after468` 使用第 420 包候选摘要和两个已预留批次的清单，核对 [144 份来源](results/route_coverage420.json)。`python continue_ranges.py --after468` 生成或验证六份固定清单。不得使用后续效果重排。
2. `python continue_ranges.py --after468 --follow` 等待第 445～468 包开始处理后预取下一批，逐批等待前序存储回执再解码。日志 next612。两台机器各保留一个常规解码队列。中断时先核对原分卷的远端进程与签收状态。
3. `python audit_body_queue.py --after468 --follow` 巡检输入和分卷回执，独立生成 body_queue612，日志 queue612。首次读取全部 612 包的可用回执可能需要数分钟。
4. `python follow_coverage.py --after468` 等待第 468 包联合清单发布，再从第 492 包开始逐批复核，日志 follow612。第 468 包之前仍由原有任务推进。

[五类业务后续验证与复查命令](business/OBSERVATION.md)。

[业务 SQL 试点](business/README.md)固定使用第 420 包快照。四份新回执依次为 globalparents420、bizsource420、bizcheck420、bizprofile420。核对脚本与原查询使用 `python business/verify.py`。追加新规格时另立版本并锁定旧版 SQL 清单，以免改变旧回执的输入摘要。

## 第 325 至 468 包与历史分区迁移

在 dataset/history 下使用 Python 3.12。先核对本地进程、private/logs 同名 out 和 err、远端工作进程和清单，再按需单独续跑缺失任务。并行任务各自只保留一个写入进程。不要同时运行旧版跟踪程序。

1. `python land_history289.py` 对照本地逐月哈希与 gpu04 回执，保留已完成分组，检查断点后继续传输。日志 land289b。先看 [289 月末次观察](results/history289_latest.json)和[另 286 月事件进度](results/history289_events_progress.json)。最新三个月在原路径。
2. `python follow_archivelinks.py` 在第 3、6、12、24、36、48、60、72 组传输通过后分别核查 58 个父修订及 604 个孤立创建页。日志 links289。每轮从原断点重算，使用[当前最长已验窗口](results/archive_links_progress.json)，各轮计数不能相加。
3. 按[交叉核验报告](FULL_HISTORY_CHECK.md)检查第 324 包对应的 horizon、horizoncheck、parentaudit、spacenames 回执。用 `python route_coverage.py` 复核固定[取证次序](results/route_coverage324.json)。`python continue_ranges.py --after324 --follow` 分六批下载、核验并在双机解码。日志 next468。使用 `python audit_body_queue.py --follow` 独立巡检下载和分卷回执，日志 queue468。
4. `python follow_coverage.py` 依次等待第 348、372、396、420、444、468 包，完成候选差异、附加核验和排除复核后才发布[联合清单](results/review_status.json)。日志 follow468。对外使用 fixed_2348.unresolved，不能直接使用 guarded_status 的中间值。抽样开关保持关闭。

## 孤立创建记录、修订链与第 324 包

以[合并复核状态](results/review_status.json)作为对外统计入口。`review_status.py --follow` 在每批附加核验后运行 exclusion 和 followchain，保留各批次原始回执，另存以双名册复查排除项的结果。检查 private/logs/reviewstatus324。gpu04 的 `exclusion276/reviewed_safe.parquet` 和 `exclusion276/todo_safe.parquet` 为复核后的判定与去重队列，`reopen.parquet` 为重新待核的排除项。主清单的 conflicts 只覆盖其对应核验阶段，不能代替对照检查。

先看[核验记录](CREATION_AND_CHAIN.md)与 [跨月查找进度](results/parent_months252_progress.json)。核实正在运行的进程和最近一份回执后再续跑。各任务只运行一个写入进程。

1. Python 3.12 的 `creation_trace.py` 对一月原始文件重取创建字段，复用已存在的校验结果。依次运行 `python run_evidence.py creationaudit creationaudit252 252`、`python run_evidence.py chainaudit chainaudit252 252`、`python run_evidence.py longtrace longtrace252 252`。第一项只用于事后诊断。后两项从未定队列出发，不读首次修订字段或事后名册。
2. `trace_parent_months.py` 对 58 个停在既有证据之外的父修订号从 2024 年 11 月向前查到 2015 年 5 月。只用已闭合分区，逐月核对原件哈希，保留断点。完成后上传到 gpu04 的 parent_months252，日志为 private/logs/parents252。匹配其他页号时保留两端，不转移归属。
3. `python run_evidence.py followchain followchain276 276` 按第 252 包固定基准复算增量。`trace_tied_increment.py` 查本批同秒集合与十二月、一月事件，`verify_tie_months.py` 按实际月份补查。二者都不改候选。
4. `route_chain.py` 从期初前证据生成第 301～324 包顺序。`continue_ranges.py --after300 --follow` 预取后等待第 300 包目录。第 324 包传输沿用已有的回执恢复机制。日志为 private/logs/next324。新版 `audit_body_queue.py --follow` 另写 body_queue324.json，旧进程的 body_queue.json 只到第 300 包。
5. 已启动的 `audit_guarded.py --follow` 负责到第 300 包的主清单。`follow_reviews.py` 等主清单发布后自动跑第 276、300 包的 guarddelta、queues 和 blindspots，之后负责第 324 包的主清单及这三项核对。查 private/logs/followreviews324。第 324 包沿用 node_reframe252.py 的计算逻辑，仅在生成执行代码时放宽包号白名单。按实际执行版本核对摘要。下文第 276、300 包的手动操作仅用于补跑，勿与跟踪进程并行写入。

## 跨页版本检查与第 300 包之前的任务

第 252 包的候选与回执已复核。gpu04 上的 `childguard252/held_all.parquet` 有 1,915 页，合并历史归属和 XML 异常后的 `queues252/todo.parquet` 有 2,270 页。每批在 audit_guarded 发布成功后另行执行以下核对。第 252 包已执行完毕，第 276 和 300 包就绪后依次替换命令中的两个包号，自动跟踪进程不执行这三项。

```powershell
python run_evidence.py guarddelta guarddelta252 252
python run_evidence.py queues queues252 252
python run_evidence.py blindspots blindspots252 252
```

从[最新清单](results/guarded_status.json)读取 continuous 和 additional。gpu04 目录 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/childguard228` 的 combined.parquet 保存第 228 包和两个提前分卷的候选，held_all.parquet 合并旧队列未定页和新增争议，edges.parquet 保留跨页修订。后续目录使用对应包号。详见[跨页核验记录](JANUARY_BRIDGE.md)。

1. [分卷队列](results/body_queue.json)按原件、分片回执和期初投影校验结果区分本机预取、分片核验、服务器目录和可用于总体核对的批次。Python 3.12 的 `audit_body_queue.py --follow` 首次全读摘要，后续复用已核验的只读文件信息。重新启动可全读。第 247 和 251 包均已核对远端文件后取回回执，历史错误记录查 recovered、open_errors。
2. `python route_guarded.py` 从第 228 包检查点确定第 277～300 包的核验次序。Python 3.12 的 `continue_ranges.py --after276 --follow` 等第 276 包目录完成后再上传处理，保留原有顺序。分卷传输和目录校验现已支持到第 300 包。日志分别为 private/logs/bodyqueue300 和 next300。
3. 顺序执行 `python run_evidence.py 类型 类型228 228`，类型依次为 bridgegap、checkgap、childguard、childcheck、blindspots。只有最后的 blindspots 使用流量作缺失诊断，不能参与判定。checkgap 与 childcheck 只提供事后对照。用 `python audit_guarded.py` 复算各层配额，检查上游来源与各项转移。旧的 exposure_status、identity_status 是中间结果。
4. `python audit_guarded.py --follow` 等待第 252 包的 exposure252，再核对一月名册、跨页父子关系和事后差异。随后逐批等待第 276、300 包目录，附带运行前置身份与观察期复核。日志在 private/logs/guarded300。跟踪脚本不自动处理新增冲突，核对最后一个成功回执后再续跑。blindspots 的固定报告保留第 228 包口径。各阶段仅运行一个写入进程。

## 历史记录 · 第 228 包及两份补充分卷之后

核对[身份和访问日期](IDENTITY_REVIEW.md)及[校正后清单](results/exposure_status.json)。gpu04 的 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/exposure228/combined.parquet` 保存校正结果。身份判定表在同级 integrate228，二月对照在 postaudit228。先核对工作进程、回执和日志，避免重复启动。

1. 第 204 包起，run_evidence.py 调用 node_ancestry204 和 node_lineage204，分别保留历史争议全集与当前仍留存的页号。第 204、228 包在 reframe、compareframe 完成后依次执行 `python follow_identity.py 204` 和 `python follow_identity.py 228`。仅当对应阶段尚未完成时才需补跑。
2. 第 228 包校正使用 `python run_evidence.py exposure exposure228 228`。运行 `python audit_identity.py`、`python audit_exposure.py` 核对来源、资格转移、观察天数、分层数与配额。以 exposure_status.json 为准。identity_status.json 的 ranges_229_252 汇总有效回执，热度与配额为校正前的中间数。旧失败记录应扣除已补回的分卷。
3. Python 3.12 的 `continue_ranges.py --after228 --follow` 在两台服务器续跑至第 252 包。`python follow_identity.py 252` 等待连续目录，核对第 229、230 包在新目录中的两个方向集合差均为空，再进行身份复查。`python audit_exposure.py --follow` 等待复查后校正和发布。若新证据引起校验失败，停止该阶段发布，核查原始记录并保留旧回执。
4. `python route_unresolved.py` 按第 228 包时点输出未定页分卷清单。Python 3.12 的 `continue_ranges.py --after252 --follow` 先预取第 253～276 包，第 252 包目录完成后再处理。第 276 包仅生成分卷目录，需另行核对新证据才能更新总体。不要把取证顺序用作抽样权重。
5. 进程日志在 private/logs 的 next252、identity252、exposure252、next276。SSH 断开后检查远端清单，确认无同卷写入后用 Python 3.12 的 `resume_body_jobs.py --recover 分卷号` 校验并取回回执。第 212、233、239 包已恢复。健康汇总未覆盖所有复核进程，检查日志和 .proof 的时间。单次循环累计两项失败会暂停 90 秒，由 resume_body_jobs 重新读回执后续跑。

## 历史记录 · 第 180 包及两份补充分卷

优先看[合并进度](results/reframe_status.json)和[核查报告](DISPUTE_RECHECK.md)。continuous 表示已连续核准的最后一包。additional 中的第 229、230 包属于下一段常规分卷，因集中覆盖新建页而提前处理。两包是统一清单的一部分，进入连续目录后禁止再次合并。历史 adjusted_status 仅提供不含两包的基准及传输进度。

1. Python 3.12 的 priority_ranges.py 固定第 229～252 包顺序，只处理前两包。stage_priority.py 核对原件凭据，保留第 229 包期初投影，用第 230 包原分片的投影在 gpu04 交叉查询。后续处理 229～252 时复用这两包回执。当前连续后台队列计划到 228，尚未启动第 231～252 包。
2. 按 `python run_evidence.py 类型 类型156 156` 的参数顺序执行 incident、closeout、countercheck。156 对应固定争议队列，closeout 还依赖第 180 包及两个补充分卷。countercheck 只核验中间结果。随后按相同规则以 180 执行 reframe、compareframe 和 checkrange。后两项只能用于事后对照。
3. `python audit_reframe.py` 独立检查各层人数、份额、期望、证据摘要和变动人数。`python follow_reframe.py --follow` 等待已启动的 follow_adjusted 完成第 204、228 包，然后按同一规则复算。复核脚本遇到新的证据冲突会中止发布，保留最后通过核验的清单。批次不可直接累加，后续冻结前要再次检查全部新匹配的争议页。
4. 任务日志分别为 private/logs/next228、adjust228b、refined228 的 .out 和 .err。SSH 失联后先确认远端已有的分片与摘要，在同一分片没有写入者时才用 Python 3.12 的 resume_body_jobs.py --recover 加分卷号恢复回执。进度表的旧错误可能滞后，应同时检查 .proof 和背景跟踪时间。不要重复启动尚在运行的进程。

## 完整索引与调整后的总体

第 156 包已完成双机目录发布和调整后复算。跟踪日志为 private/logs/next228.out 和 private/logs/adjust228b.out，同时检查同名 .err。第 132 包的 lineage、unlinked、paircheck、adjust 保留带 132 后缀的原程序，入口按批次选择。第 156 包起对已定位的两个同秒修订页重读第 146、151 包原始期初记录，核对独立事件和父子关系。新出现的同秒修订需另行核对，不能自动套用这两页的结论。

先看[最新已核清单和分片进度](results/adjusted_status.json)及[核验报告](FULL_INDEX_AUDIT.md)。以 adjusted_checkpoint 读取完成成员调整的批次。每批的 proofs 是已收齐的独立分片凭据数，catalog 表示目录和期初投影均有回执。两者都不能替代调整后的成员复核。历史 phase2_status 只记录调整前的清单。

1. `snapshot_index.py` 从原始 27 份压缩档提取全部主空间的页号、版本、父版本、秒级时间、长度、角色与正文模型。`stage_snapshot.py` 按摘要续传到 gpu04 的 stubmain。`collision_holders.py` 按 18 个月来源摘要回查 848 个竞争标题的所有持有者。两项投影都只用于核验，保留原件。
2. 第 132 包已完成下文基础检查。此后按顺序用 `python run_evidence.py 类型 类型132 132` 核对 timeline、superseded、paircheck、adjust。依次处理移动与页号归属、全主空间版本、历史同名竞争和清单调整。可选的路径诊断按 pathcheck、boundaries、causes 顺序执行。它们只新增诊断回执。所有交叉核验在 gpu04 进行，遇到已发布同名目录时先比对摘要和输入。
3. `python audit_adjusted.py` 从回执独立复算每层分配、正文覆盖期望、60 天总量以及变动人数，生成仅含汇总的分层 CSV。已有文件只作比较。`follow_adjusted.py --follow` 发布 adjusted_status，等第 156 包基础核对完成后接续新版核对，再逐批推进至第 228 包。若历史输入或不变量变化，按最先失败的断言检查，不能沿用旧统计。
4. 第 157～228 包保持每批 24 包，清单为 [157～180](results/ranges_157_180.json)、[181～204](results/ranges_181_204.json)、[205～228](results/ranges_205_228.json)。Python 3.12 的 `continue_ranges.py --follow` 先预取本批原件，等上一批双机登记后再启动处理。两台服务器分别保留一条低优先级 CPU 解码任务。新增文件传输按偏移量继续，按完整文件摘要发布。进程仍在时不要重复启动。
5. 后台日志为 private/logs 中的 next156、next228、audit156 和 adjust228。旧批次报告中的失败项可能已在重连时修复，结合每包 proof、done、远端 UPLOAD_SHA256 清单与当前进程判断。不得删除未完成的临时文件或替换既有分片。

## 期初正文核对与历史修订元数据

先看[第 132 包说明](REVISION_OWNERS_AND_ACTIVITY.md)和[当前汇总](results/phase2_status.json)。脚本在本目录运行。历史数据目录为两台服务器的 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。先查进程、日志和已闭合回执，已有写入进程时不重复启动。执行 `python audit_revisions.py` 检查证据引用、逐层名额及预期覆盖，不会抽取页面。

1. 原始修订索引由 `stub_fetch.py` 对照清单分段下载，`stub_index.py` 校验后提取目标页面并在第 27 份闭合时向 gpu04 发布。Windows 的 private 目录为中转。原件经 `stage_stubs.py --raw` 分批在 gpu05 的 stub_raw 下校验登记。前 16 份的独立预览由 `stage_stubs.py --preview` 发送到 gpu04 的 stub16。完整投影用 stub23。两组结果有包含关系，不可相加。
2. 第 132 包回执按顺序由 `python run_evidence.py refresh refresh132 132`、`python run_evidence.py ancestry ancestry132 132`、`python run_evidence.py activity activity132 132` 和 `python run_evidence.py unlinked unlinked132 132` 生成。前 16 份预览另用 `python run_evidence.py lineage lineage132Preview 132` 和 `python run_evidence.py coverage coverage132Preview 132`。已有版本仅在脚本和输入摘要一致时回读。发现冲突保留原件，单独排查。
3. `follow_evidence.py` 监听第 156 包双机回执和 27 份索引完整投影，再触发相应批次的正文、归属、热度及配额核对。未决页复核 unlinked 独立运行。`phase2_status.py --follow` 汇总不同版本的进度，配额试算的 archive_checkpoint 与 metadata_parts 分别表示使用的正文包数和元数据份数。抽样清单未生成。
4. 正文扩充使用 Python 3.12，按已固定的 24 份清单运行 `resume_body_jobs.py --run --start 133 --after 前一进程号`。日志见 private/logs/next156。SSH 中断后，先查分片进程、远端校验清单和本地 proof。第 139 包已[重新核验回执](results/p139_reattached.json)，批次进度在下一次汇总前会保留旧错误。第 156 包目录登记之前，不把独立分片计入已完成的总体复核。
5. 更早月份按 backfill、frame、latest 顺序处理。`health.py --follow` 分别检查进程、月分区来源与连续页号计数。检查 private/logs 下的 backfill2、frame2、latest2、health2 时，以记录时间和进程为准。旧错误日志不能用来判断本次是否终止。

## 完整 60 日及第 108 包之后

先读[统一口径与配额试算](WINDOW_AND_STRATA.md)。正文入库的累计分卷数和已完成逐页核验的分卷数分别报告。现有第 108 包的完整日指标在 aligned108，身份与版本冲突在 ownership108。资料均在 gpu04 的 phase2_20261225 目录下。复核命令为 python guard_rules.py、python audit_108.py 和 python phase2_status.py。第二条命令复算配额，已有 CSV 时只比对其字节。

1. 公开日志由 move_source.py 对照校验清单读取，只导出限定动作字段。guard108 在接触访问量前依据 guard_rules.py 和 node_guard.py 审核身份。deltaDaily60 独立读取 60 个分区。aligned108 以第 72 包逐日表为基准，重算变动页面并检查 1,738 页对照。
2. age_sources.py 保存固定 52 个月的来源和较早修订投影，补传 2024 年 11 月事件。strata108 使用第 108 包候选试算三维名额，ownership108 另按修订号反查最近 90 日不同页号，不据此替换页号。上述远端计算均由 run_evidence.py 按任务类型、回执名称和数字参数调度。已有清单和脚本摘要一致时只回读。
3. 第 109 至 132 包的运行日志为 private/logs/next132.out 与 .err，进度见[本批回执](results/ranges_109_132_progress.json)。Python 3.12 使用 resume_body_jobs.py --run --start 109 --after 加前一进程号。断线时先看远端源文件、分片进程与清单。工作进程在重试时会短暂重数本批，待 .proof 和完整目录回执再确认已验收。运行中禁止重复提交同一包。新目录发布后独立复核后续分卷，不能直接沿用旧分层人数。

请先读[4,994 页复核与 12 月名册](HELD_IDENTITY.md)和[正文与日统计进度](results/phase2_status.json)。[68 包的争议与热度](DISPUTES_AND_HEAT.md)保留为前一轮记录。原回放与原日分区工作进程仍服务于第一轮名单。新增流程仅使用完整回执读取日分区，按更正后的名单重新计数。不得将原窗口列直接复制到新名单。

## 名册、正文、日分区的续跑顺序

1. 工作目录为 dataset/history。先检查 private/logs 下的 continue_bodies、overlay84、next108、days72、follow72b、review_next 和 stage_prior_days。分别核对存活进程、最后更新时间、服务器清单与本机 .proof。SSH 断开可能发生在远端完成之后。已有分片但没有清单时先查进程及文件完整性，禁止覆盖。服务器统一使用 gpu04 和 gpu05 的 /data1/jgd/workplace/agent_trace_dataset/phase2_20261225。
2. 争议复核以 held_history.py、held_december.py 和 held_chain.py 为输入准备和父链测试。run_held.py 生成 heldIdentity72 与 scope72。全表名册和逐页证据采用 openingAnchor72，首次输出时清单路径冲突已修复。未采用的 anchor72 暂存件经双向逐行比对后独立登记为 unusedAnchorScratch，旧事件清单已复验。不要把暂存件当成第二份证据。
3. 逐日计数先查原名单的 priorHistory01 和 idViews01。scope_days.py 不带参数仅读取 gpu04 已有回执，禁止对在运行的服务重复传入 --start。follow72.py --follow 在本机等待 60 天齐备，再运行 scopeWindow60。phase72_progress.json 中 matched_text 与 still_uncertain 特指第 72 包基准。时间戳不一致时各阶段可能暂时倒挂。
4. 第 61 至 84 包与第 85 至 108 包依次运行。后者由 Python 3.12 的 resume_body_jobs.py --run --next --after 加上前一进程号排队，等待前一进程退出和 xml84_months18_storage.json 完成。--recover 加分卷序号只用于确认原任务不会继续写入后回读服务器清单。下一批用[固定文件清单](results/ranges_085_108.json)，核对前批路由无交集，不依赖访问量。
5. body_extension.py 84 等待原始分卷证明。run_evidence.py tied tied76 76 回读三页原始记录。continue_review.py --follow 在 extension84.json 出现后生成 review84，待第 108 包目录齐备再生成 extension108 和 review108。无参数时仅更新 body_and_days.json。新增分卷均从第 73 包累计，禁止把几个累计结果相加。复核表与 delta.parquet 保存在 gpu04 对应 review 目录中。
6. review84 与 review108 是同秒复核前的中间结果。run_evidence.py terminal terminal84 84 已对剩余同秒页回查原始分卷。phase2_status.py --follow 等待 review108 发布后继续核验，最终采用 gpu04 对应 terminal 目录下的 review.parquet 和 delta.parquet。无参数读取各流水线回执并汇总。维护中的统计以[完整状态](results/phase2_status.json)为准。
7. 后续冻结前须按最终候选重做窗口身份、逐日归属、总量及敏感性核验。不能只扣除失效页的原总量。需对新增页回读原始日分区，检查更名竞争和角色变更。全量日统计完成仍不触发抽样。

## 期初历史存续与访问量的当前任务

- 复核期初争议与热度时，运行 `python audit_disputes.py`、`python heat_receipt.py` 和 `python watch_heat.py`。12 月名册仅在源文件、分区和服务器分组回执全部通过后用于交叉核验。首批 68 包正文核验使用 `checkpoint68.py`。分卷 69 至 71 在 SSH 中断后由原进程重新读取校验回执，保留失败日志。
- `standby_days.py` 是最长 36 小时的访问量下载后备进程。只有主下载器耗尽网络重试且两端下载进程均已退出后才接手缺失日期，遵守服务端退避。只有原下游因上游错误标志退出才接手对应的日分区。数据内容、摘要、残缺输出或未知异常需要另查。不要与其他恢复进程同时启动。检查 `private/logs/standby_days.*`、`revised_watch.*`、`receipt_watch.*` 和各日期回执。

先看[本轮报告](OPENING_HISTORY.md)，再执行 `python audit_opening.py`、`python audit_frame.py`、`python test_sample_design.py`。首项验证已到达的回执及交叉结果。打印通过只表示现有数据守恒，不意味着 60 天全部就绪。主任务看 `results/health.json`，额外任务看下列各自的日志。操作服务器先查身份、磁盘、负载、远程 INDEX 和 AUDIT_LOG。新版本使用新目录，禁止覆盖。

1. gpu04 用 `runtime/python313/` 内独立、核对过 SHA-256 的 DuckDB 1.4.3，启动时显式使用私有 Python 3.13 和低优先级 CPU。无需改系统包。已用 `run_opening.py openingHistory01` 完成一轮回放，之后用 `check_replay.py` 只读比较事后名册。逐页结果在服务器，摘要在 `results/openingHistory01.json`。路线用 `replay_routes.py` 复核，缺号见 `historical_exception.py`。早期快照原文单独保存，不合并为完整修订史。
2. [60 包验收](results/xml60_months18_storage.json)后 `extend_bodies.py --run` 在 Python 3.12 上继续 24 包。第 63、64 包经断线恢复，[第一份](results/p63_reattached.json)和[第二份](results/p64_reattached.json)均已重查整组摘要、正文分块与期初索引。旧日志 `private/logs/extend_bodies.err` 留下两次中断。接续进程为 `resume_body_jobs.py --after 27548 --run`，看 `private/logs/continue_bodies.*`，已验证的文件跳过。运行中不重复启动。仅在确认原任务退出且远端完整后才对未收回执使用 `--recover` 加数字。禁止清理残片。完成后 `body_replay_check.py 84` 等待已核实上传清单再核对，前 60 包报告为 [bodyMatch60](results/bodyMatch60.json)。
3. `fetch.py` 从窗口近端取数，`traffic_early.py` 从 12 月 2 日补抓，剩余不足 6 个未开始日期即让给主进程。两端分开临时路径，按原目录大小与 SHA-256 登记，下载器对限流退避。只有原有入库、查重、关联进程写正式分区。检查 `private/logs/early_daily.*` 和 [60 天进度](results/traffic_before_opening.json)。首次尝试误读小时表后在开始下载前停止，已按 views- 筛选日表。
4. `stage_prior_days.py` 检查已封闭的关联分区后断点传到 gpu04，回执见 [prior_storage](results/prior_storage.json)。[同名核验进程](results/priorHistory01_worker.json)与[目标页号复算进程](results/idViews01_worker.json)在服务器按日处理。各自日志位于 `method/<任务名>/run.log`。本机 `private/logs/prior_watch.*` 和 `id_watch.*` 只取回执。用 `python run_prior.py priorHistory01` 和 `python run_prior.py idViews01` 可单次刷新。不要对已存在的目录再指定 `--start`。首日的标题差异检查为 `traffic_name_audit.py`。
5. 完成条件包括 60 天逐日原件、入库与键检查、关联与迁移、两套统计各自 60 份回执及各自窗口汇总。核查没有日期缺失、逐日访问量守恒、同名结果逐页一致、缺页没有按零填充，并比较两种口径的热度分层差异。输出齐备也不自动抽样。

[进度汇总](results/opening_progress.json)由 `opening_progress.py --follow` 定时检查，`matched_days` 是所有环节均有回执的日期交集，`logged_visits` 等只计这些日期。下载为完整文件落盘数，日载入还需检查对应原件摘要。服务器回执由两个观察进程每 180 秒更新，可能滞后。60 天齐备且两套窗口汇总都已发布时自动核对逐页同名结果，输出 `results/prior_bin_check.json`。两张交叉表分别比较全窗口无歧义统计（含未知层）和同一稳定时段内的两种计数，后者仅用于诊断。检查 `private/logs/opening_watch.*`。服务器回执已全但本机未生成汇总时，先刷新两个服务器观察结果，再单次运行 `python opening_progress.py`。

## 期初名册与 15、18 个月回溯

36 包完成后用 `check_cutoffs.py` 核对严格早于 2 月 1 日和 3 月 8 日的不同页号数。依赖 gpu05 上的只读分片。`active_replay.py` 在 1 月名册通过整表核验后检查单一标题修订链的入口。延长回溯用 `extend_frame.py 18`、`sensitivity.py`，不覆盖原来的 15 个月核验结果。

[进度汇总](results/frame_progress.json)由 `frame_progress.py --follow` 定时读取各任务回执。核对近十天的相邻修订与父版本使用 `active_chains.py`，只有窗口内一笔修订的页面无法据此确认窗口外父版本。两份名册均已验收。迁移和正文补全按各步的时间戳判断。进度中的生命周期完整、全历史完整和正式抽样字段在本建设版本均为否。

先读[总体核验](FRAME_AUDIT.md)。固定结果运行 `python audit_frame.py`。检查原后台用 `python health.py`。确认额外进程用 `python -c "from health import workers;print(list(workers()))"`。已有任务不重复启动。以下为新版本复建次序。

1. 保留 12 个月检查点，运行 `python extend_frame.py 15`、`python gap_reconcile.py 15`、`python trace_exception.py` 和 `python bridge_events.py`。分别输出结构分母、原缺口去向、跨源页号冲突及期初前十天的事件。已生成的快照拒绝覆盖。
2. 读取 `results/body_receipts.json`。它按实际回执、原件摘要与回读证明逐件汇总，原始 `next_archive_progress.json` 会暂留早期失败。任务 p17、p24 已补验，不重复运行 `resume_known.py`。首批 30 份新增归档使用 `python body_checkpoint.py 30 15`，其余合并在 36 包检查点。两份旧档仅进入目录。全 36 包的校验与上传由 `store_coverage.py 36` 等待。下批 24 包的 `expand_ranges.py --run` 使用 Python 3.12，在 36 包目录验收后才继续。若未完成检查 `private/logs/receipt_watch.*`、`store_coverage36.*`、`retry_archives.*` 和 `expand_ranges.*`。
3. `roster_source.py` 和 `roster_parse.py` 分别获取和解析 2 月 1 日页面表，1 月 23 日两条命令均加 `--january`。检查 `private/roster/` 和 `private/roster_jan23/` 内的 `progress.json`、相应日志与在写字节数。局部结果一律暂存。两份原件的摘要和完整计数通过后，以 `results/roster_verified.json` 和 `results/jan23/roster_verified.json` 为准。核验完成后 `store_coverage.py rosters` 按组复制到 gpu04 的 `rosters/`。
4. `jan_bridge.py` 只读 1 月名册和期初前事件，完整结果为 `results/january_bridge.json`。`roster_compare.py 15` 只诊断 2 月表与 15 个月分母的关系。临时输出不可作为正式分母。前 8 个解析分区的复核使用 `silent_pages.py preview <本次桥接目录名>`、`check_silent.py`、`boundary_check.py`，依次冻结候选、读 2 月表前 10 个分区、查回 2 月事件。局部结果已固化。`silent_pages.py final` 等全量 1 月表和 36 包比对完成后复核长期无事件的页面，仍不触发正式抽样。

5. 运行 `quiet_sensitivity.py` 比对固定的无事件名单，`audit_rosters.py` 复核两个全表和交集计数。`opening_union.py` 在新目录构建 1 月正文和过渡期全部事件页号的并集。读取期初前证据，保持源分类及争议记录，禁止将并集行数当作可抽样分母。
6. 后续 24 包用 `publish_ranges.py` 复核回执。指定 `--follow` 时等待逐件校验齐备，随后用 18 个月表生成 60 包检查点并发布双机目录。实际未恢复项见 `range_receipts.json` 的 `unresolved`。第 39、53 包已有独立恢复回执。前次队列的失败日志在 `private/logs/expand_ranges.err`，后续队列为 `finish_ranges`，跳过已验收件。
7. 页面表传输中断后，先确认旧的 `store_coverage.py rosters` 已退出。当前改用 `resume_rosters.py`，只允许一个实例运行。保留第一次中断的 723,517,440 字节临时文件，复制已有前缀至续传文件后追加缺失字节，完整摘要正确才将数据以硬链接发布到目标名。续传文件与正式文件共享同一份数据，勿重复计数。检查 `private/logs/resume_rosters.*`、两份 `roster_storage.json` 和 [待查页号及核验材料的迁移回执](results/opening_storage.json)。原件传输的进度不能充当已验收组数。

页面身份见 [IDENTITY.md](IDENTITY.md)，服务器切换见 [GPU04.md](GPU04.md)。复建时优先使用已校验的本地完整正文库。仍使用早期服务器原件时显式运行 `python read_redirects.py --source-gpu05`。状态库及检查点应在空的新版本目录中构建。

## 年度总体与历史正文

本轮[分层口径](SAMPLING.md)以 UTC 期初为准。基础任务之外检查 `private/logs/next_archives.*`、`results/next_archive_progress.json` 和 `results/traffic_before_opening.json`。单次核查日文件用 `python traffic_progress.py`，已有跟踪进程时直接读报告。

1. 在新构建目录中，待 2024-02 至 2025-01 各月归并完成，运行 `python population.py`、`python archive_routes.py --annual`。九个月旧结果独立固定。执行 `python test_sample_design.py`、`python sample_design.py` 前带上原始 `results/sampling_design.json`。后者仅演算配额。
2. 双机已经初始化，不重复运行 `land.py`。检查首批新增 12 包用 `python inspect_batch.py`，本地有证明文件时复用。全新构建的依赖依次为 `expand_sources.py`、Python 3.12 环境的 `expand_nodes.py` 和 `inspect_batch.py --follow`。每轮均要校对首次上传回执和远端清单，SSH 断开时先查远端进程、分片目录和清单，禁止覆盖已写入的分片。
3. 对 12 包做跨源核验依次运行 `python body_events.py`、`python enrich.py`、`python coverage_gap.py`，再运行 `python routing.py` 对照首批 14 包的路径、来源与检查点。已有年度表与跨源表拒绝覆盖。原始检查点复核见 `python audit_identity.py`、`python audit_week.py`、`python evidence.py`。
4. 后续 24 包使用 `next_archives.py --run`，需要 Python 3.12 和 py7zr，每台服务器最多一个此批解码进程。每包核对清单和一条实际期初正文，三项任务失败暂停继续派发。先查进程，若已运行则不重复启动。新一批核验后创建新版目录清单，再做跨源匹配，勿直接计入首批的核验数。

5. `stage_partitions.py` 按 `results/partition_transfer_plan.json` 将已关闭的月、日分区串行复制到 gpu04。查看 `results/partition_transfer.json`。当前两批均已启动一次性续跑监护，`retry_incomplete.py archives` 和 `retry_incomplete.py partitions` 等对应原进程退出后才检查，先保存失败记录，再补一次缺项。已有同名监护时不要重复运行。若远端已留有不完整的正式路径，监护拒绝覆盖，需比对回执与来源后另选新位置。日志分别位于 `private/logs/retry_archives.*` 和 `private/logs/retry_partitions.*`。

## 更新后的检查入口

在本目录执行 `python health.py` 查看实际文件链和进程，或阅读每 90 秒刷新的 [health.json](results/health.json)。`problems` 检查缺失的运行进程、多写者、部分文件长度、来源标识、分区集合和统计量。进程存在仍可能等待 I/O，结合 .out、.err、文件增量和时间戳判断。中断后先找最后完成的独立分区。以下四个命令各运行一份，已有对应进程时不要重启。

| 追加工作 | 首次成功启动的进程 | 输出 |
|---|---:|---|
| `python latest.py --follow` | 33644 | 仅按连续月份从新向旧归并，输出 [latest_progress.json](results/latest_progress.json)。用 NumPy 2.5.4 的布尔数组检查重复，页号超出 128,000,000 前停止检查范围，不丢弃越界记录 |
| `python cross.py --follow` | 25672 | 跟随重复键核验生成 [joint_days.csv](results/joint_days.csv) 与每日 Parquet。现行日志 joint2，旧 joint.err 是已修正的 DuckDB 查询接口问题 |
| `python health.py --follow` | 8060 | 按本目录中的 Python 进程与已完成标记交叉核验，不自动重启失败作业 |
| `python quiet.py` | 39792，已结束 | 一次性核对去年 11 月补回的页号，日志 quiet2。后续访问只用于检查遗漏风险 |

复核七日版本时，在已有数据库上依次运行 `python test_latest.py`、`python week.py`、`python audit_week.py`。最后一项仅需导出结果。新工作区满足连续七日的原表、重复键和关联分区要求后，先跑 `python catalog.py week`。已有版本不会被改写。初始三个 UTC 日与七日检查点共享同一套事件和财务证据。

现行 `watch.py` 仅负责 97 日原始访问量的 `full_days` 检查点。待 97 日关联分区也齐全后，使用 `python catalog.py joined_days` 与 `python verify.py joined_days` 核对完整关联版。跨月记录是期初证据，尚未自动决定各页是否可抽样。已完成的七日复核可见 [COVERAGE.md](COVERAGE.md)。

所有命令均在项目的 `dataset/history` 目录运行。2026-12-25 的首版使用 Windows Python 3.14.10、DuckDB 2.0.1、lxml 6.1.3、requests 2.34.2、psutil 7.2.2。项目沿用第一阶段的本地依赖路径。不要用 Python 优化模式，验证依赖断言。数据库及原始输入位于忽略目录 `private/`，只提交小型结果和代码。

## 查询与独立核验

```powershell
python -X utf8 ../unified_timeline/verify.py
python -X utf8 evidence.py
python -X utf8 watch.py
python -X utf8 verify.py first
python -X utf8 observe.py first
```

前两项只核验小型导出物和清单。第三项实时读取分区进度。后两项要求本机有完整首版输入，分别重跑数据库检查和父子修订比较。重复运行保留首轮通知记录，新通知写入私有日志。数据库中的 Parquet 视图绑定绝对路径，移动工作区后需按输入清单在新路径复建。检查点编号 `first` 固定在首批三日访问量，后台新增分区不会改变它。

```python
from service import Store
db = Store("first")
try:
    s = db.snapshot("alpha", "2025-02-22T00:00:00Z")
    print(db.fact(s, "CBOE", "us-gaap:Assets", "iso4217:USD"))
    before = db.snapshot("alpha", "2025-02-01T00:01:36Z")
    after = db.snapshot("alpha", "2025-02-01T00:01:37Z")
    token = db.token(before, "wiki_doc", 75943411)
    print(db.page(before, 75943411), db.page(after, 75943411))
    print(db.revalidate(after, token))
finally:
    db.close()
```

## 当前后台任务

首轮并发任务使用本机用户进程，退出登录、关机或网络中断可能暂停。实时查看 [进度](results/progress.json) 的 UTC 写入时刻和 `private/logs/` 对应的 .out 与 .err。该进度每 90 秒更新下载、日导入和前史三个进程的状态，不追踪全部辅助任务。不要仅凭旧进程号认定作业仍在运行。对同一目录不要重复启动相同写入任务。

| 任务与启动日志名 | 首轮进程号 | 输入及输出 |
|---|---:|---|
| `fetch.py`，traffic | 26204 | 从[日文件清单](../unified_timeline/results/traffic_sources.csv)顺序续传 user 文件，临时后缀 .incomplete，完成后独立计算本地摘要。无官方摘要的数据依靠目录长度、解压和行校验 |
| `importer.py traffic`，views2 | 36756 | 导入 `private/views/`。仅完整的 Parquet 与 JSON 对可用。更早的 views.err 是已修复的首次导入日志 |
| `backfill.py`，backfill | 47636 | 先处理本地三份早期存档，再从 2024 年 11 月向前取数。共 287 个月约 126.06 GB 压缩输入，另需分区与临时空间。每月开始前检查 Q 盘至少剩余 210 GB |
| `frame.py`，frame | 50692 | 处理上述月份和两个月基期，记录正页号月末观测、并列和异常。全量输出 `results/frame_months.csv`。仍需跨月解析生命周期 |
| `check_keys.py`，keys | 39336 | 以完整三字段复查哈希重复的组合，结果见[逐日检查](results/traffic_keys.csv)。不删除重复行 |
| `watch.py`，watch | 54420 | 跟踪三个主进程。97 份日文件导入后建立 `full_days` 并运行 verify。该版本只扩大日文件覆盖，尚须另查重复键、前史及正文完整性 |
| `bodies.py`，bodies | 53324 | Windows 本地 py7zr 备用解析，Python 3.12。耗时较长，首版读取的是下述已完成的服务器输出，不能叠加计数 |

检查故障时先读取本次 .err 和完成标记。网络限速、连续七次读取失败或空间不足时会暂停相应步骤。确认旧进程已退出且原因消除后，按表恢复相应脚本，给每个进程分配新日志名。若旧 traffic.err 或 views2.err 非空，先排查对应错误，恢复时保留原日志并调整读取的日志路径。按 `python watch.py 下载进程号 日导入进程号 前史进程号` 启动进度记录，已结束的任务传 0。没有系统级定时任务或服务。存在未完成的 .building 文件时检查日志并用新版本名构建，保留旧件核查。

## 全新目录复建顺序

1. 依照[上阶段复建说明](../unified_timeline/REPRODUCE.md)准备输入，来源见[事件与 XML](../unified_timeline/results/wiki_sources.csv)、[财报原件](../unified_timeline/results/finance.csv)。不要把联系信息放入代码或结果。先运行 `python reports.py`，再将下列四个月事件导入。重复导入已完成分区会跳过。

```powershell
python importer.py 2026-11.enwiki.2024-12.tsv.bz2 2026-11.enwiki.2025-01.tsv.bz2 2026-11.enwiki.2025-02.tsv.bz2 2026-11.enwiki.2025-03.tsv.bz2
```

2. 运行下载与日导入。按 [first_parts.csv](results/first_parts.csv) 准备 2 月 19 至 21 日的三份访问量。可通过 `python importer.py 文件名` 导入已有文件。前史与月末摘要独立进行，不并入首版事件总数。
3. 在 gpu05 的个人目录 `/data1/jgd/workplace/wm_history_20261225` 已生成两包已核验的 SQLite 和导出物。复建应另选空目录，复制 `xml_linux.py`、`export_text.py` 和两个官方 7z 包。逐包执行 `python3 xml_linux.py 文件名 官方SHA256`。解码器仅适用于代码中锁定的两份归档，不能照搬至其他包。待两包均完成后执行 `python3 export_text.py`。复制两组 `.7z.tsv.gz`、`.7z.rel.gz`、`.7z.json` 和 `articles.gz`、`articles.json` 至本机 `private/text/`。复核传输前后的 SHA-256。运行 `python payload.py` 建立按内容摘要检索的正文包。
4. 运行 `python catalog.py first`，再从本页开头重跑核验。目录中的 `wiki_event`、`pageview` 是只读分区，`verified_document` 关联事件与正文，`relation` 按修订存储候选目标，`numeric_fact` 按业务期间与单位保留简单事实。数据库文件和中间件都不属于请求可见的公开工具目录。

## 下一次放行前

核对 `stopped_before_completion`、各日志、所有分区数量和时间范围。任一缺失都保留缺失状态。下一步按月末观测追溯页面身份，逐项说明同秒变动、无页号、编辑早于创建、跨包正文、重定向和全站排名分母。待候选总体冻结后再按分层和固定随机种子抽样。去重计量以可核验业务记录为准，原档、索引、重压缩副本和中间文件不重复计算。
