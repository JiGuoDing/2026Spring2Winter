# 统一数据集的双机分片与迁移

**2026 年 12 月 28 日**　两机共同路径为 `/data1/jgd/workplace/agent_trace_dataset`。总量不设硬上限，继续记录物理字节和两机比例，优先向占用较少节点分配新卷。当前[历史队列及复核进程](RUNBOOK.md)接至第 1,332 包。[统一负载](unified/README.md)按原始到达顺序在 gpu04 执行 Wikimedia 查询，在 gpu05 执行财报查询，均使用独立线程和只读业务输入。

**第 324 包后**　两机继续分卷处理 XML。gpu04 的 phase2_20261225/history289/latest 已保存 [289 个月末次观察](results/history289_latest.json)。history289/events 正按新到旧补入 [286 个月事件](results/history289_events_progress.json)，另三个月沿用 partitions/events 下的 2024 年 11 月至 2025 年 1 月。两类分区分开读取，按清单逐项核验。Q 盘仍保留迁移源和下载暂存。见[核验说明](FULL_HISTORY_CHECK.md)。

**当前版本**　[分卷、总体与配额](results/adjusted_status.json) · [第 132 包路由](results/catalog_xml132_months18.json) · [全量修订核验](FULL_INDEX_AUDIT.md)。gpu05 的 stub_raw 保存 [27 份源文件](results/jan_stubs_storage.json)，gpu04 的 stubmain 保存[主空间版次与时间投影](results/snapshot_storage.json)，stub23 保存定向核验的标题与内容摘要。adjust132 下的 combined、excluded、reviewed 三份 Parquet 分别保存候选、移出记录和原 4,994 页复核结果。其后每版另建目录。所有路径相对于两台主机的 phase2_20261225。

**第 60 包正文目录**　[双机 62 份归档的位置](results/catalog_xml60_months18.json)，其中 60 份为新增归档，2 份为早期 SQLite 库。[两端回执](results/xml60_months18_storage.json)与[新增 24 包](results/ranges_061_084_progress.json)独立计量。两份页面表的 16 组原件与解析数据均已迁入 gpu04 的 `rosters/`。核查 [1 月回执](results/jan23/roster_storage.json)、[2 月回执](results/roster_storage.json)和[期初并集的 7 组回执](results/opening_storage.json)。

**当前存续与流量数据**　gpu04 上 `openingHistory01/` 保存存续回放，`bodyMatch60/` 保存与正文的逐页交集，`priorHistory01/` 与 `idViews01/` 存放同一批流量的两种统计。原件仍有本机暂存。[续跑与诊断](RUNBOOK.md)列出服务器进程和日分区检查方法。不要按目录大小估算有效数据量，续传文件可能和正式文件共用硬链接。

**已关闭分区**　[本批 26 组](results/partition_transfer.json)对应 2024 年 12 月至 2025 年 3 月的 4 个月事件分区，以及 2025 年 2 月 9 日至 3 月 2 日的 22 组访问量关联结果。gpu04 已核验 5,711,879,029 字节。2 月 27 日只补缺件，3 月 2 日经重试完成。这个范围不含期初前 60 天，不能据此宣称分层输入已就绪。

**补充核验数据**　`store_opening.py` 在期初待查页号并集核验后，向 gpu04 的 `review_018/` 和 `population/` 追加证据与逐页记录。按 `results/opening_storage.json` 中的实际回执验收 7 组，页面表的 16 组另计。主机上的正式建设目录仍为 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。上传中的临时文件不计入可读目录。本机保留原件，尚未切换为仅使用服务器。

**新增检查点**　[30 份新归档和两份旧归档的双机目录](results/catalog_xml30_months15.json)已发布到两端的 `routing/`，gpu04 的 `population/` 已保存 15 个月分类、期初前过渡事件、跨源比对和缺口。[新增回执](results/xml30_months15_storage.json)与下文首批 123 件独立计量。后续清单按完成批次追加，禁止将多份目录的相同分片重计。

**gpu04 保存主目录、财报、期初总体和部分历史正文，gpu05 保存其余正文分片。** 两台主机均使用 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/`。同名路径位于不同文件系统。新建版本和已有项目隔离，未修改旧实验数据。当前是分片存储与回读验证，跨节点查询服务和生产性能尚未验收。

[首批存储核验](results/storage_verified.json) · [分片目录](results/shard_catalog.json) · [分片回读](results/node_shards.json) · [年度归档需求](results/annual_archive_summary.json) · [后续进度](results/next_archive_progress.json)

## 已交付的建设检查点

|主机|已通过清单复核的文件|物理字节|内容|
|---|---:|---:|---|
|gpu04|77|2,016,006,315|核心数据库与证据、年度候选和缺口、抽样规则、分片目录、6 份新归档及索引正文|
|gpu05|46|7,048,190,902|原两份归档与 SQLite 库、6 份新归档及索引正文、分片目录|

2026-12-25 13:51 北京时间执行两端逐件 SHA-256 复核。两机合计 9,064,197,217 字节，含原件、派生物和两份目录，不能作为去重后有效业务数据量。控制脚本、审计日志、运行中下一批不在合计内。尚未达到百 GB 有效数据目标。节点的可用空间共享，初次检查均超过 6 TiB，不代表个人配额。

- 两机的 `routing/shard_catalog.json` 相同。目录按页号范围选择主机，精确页号和版本仍须在分片验证。涉及分卷的 61 个页号先阻止单卷读取。任何未收录、失败或超时不得当作空正文或无更新。
- 新归档保存在 `inputs/`，`shards/<分片名>/` 包含修订索引、压缩正文块、期初证据和计数。[解码](pack_history.py)保留严格早于 2025-03-08 UTC 的修订，读取时核对字节与摘要，回读所有压缩块。另由[独立程序](inspect_node.py)逐包检查清单和源摘要，每包试读一条期初正文。
- gpu05 的 `legacy/` 包含两份原归档、对应 SQLite 与元数据。旧 [gpu05 来源清单](gpu05_sources.json)只记载原始位置。[读取程序](read_redirects.py)已指向新目录。gpu04 的 `core/` 包含财报 DuckDB 和九个月身份检查点等 15 件。`population/` 含年度总体、跨源初筛和待追溯清单。`method/` 保存本轮规则与代码快照，完整复建仍需项目依赖及源分区。
- [增量扩充](next_archives.py)按页号段分散安排下一批 24 包，一台一个低优先级解码进程。完成后追加新版清单并复核。当前物理布局受早期两份 SQLite 库影响，文件数与字节均不均衡。后续按实际压缩字节和读取压力调整分片，比较算法时固定位置与版本。

## 后续迁移和验收

首批复核之后又启动了[已关闭分区的增量复制](stage_partitions.py)。本轮清单固定为 4 个月事件及当时已完成关联的 22 日访问量、键核验和关联数据。在 gpu04 的 `partitions/` 下逐组新增并核对摘要。[进度](results/partition_transfer.json)单列成功字节与异常，未通过的组不计入。若连接中断，先核实服务器上该组文件与清单，避免重复写入。这部分不计入首批的 123 件。

1. 本机继续生成的访问量、结构事件、历史月、派生表和原实验数据仍待迁移。写入完成后在本目录执行 `python migration.py estimate` 更新范围，再运行 `python migration.py seal` 生成本机到 gpu04 的相对路径清单。旧的估算包含两份 gpu05 库，不能当作待传输字节。远端正文独立按节点验收，不在本机清单内重复搬运。
2. 以空版本目录逐件暂存，核对空间及现有目录，排除活动事务、临时文件、环境凭据与不明确链接。用 `python migration.py verify 目标根目录 清单文件 清单SHA256` 验证传输。已存在的目标拒绝覆盖，保留旧版和本机原件。两端新增材料均记入主目录的 INDEX.md、AUDIT_LOG.md 和版本内摘要清单。
3. 核实 Linux 用户环境与 DuckDB 版本，按各版输入清单重建有 Windows 绝对路径的视图，回查源摘要、时间界限、历史存续、重定向和权限。停用对本机路径的依赖后，再核验两机跨分片读取、节点不可达时的拒绝行为、实际通知延迟和查询成本。未通过前保留上次可用版本。删除任何副本需要另行确认。
