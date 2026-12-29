# 双领域历史业务数据库建设进度

**12 月 29 日 13 时 13 分，[本轮 92 卷收尾](results/final_evidence29.json)并完成[两机回读](results/final_evidence29_storage.json)。** 原待核 236 页中新增普通正文 73 页、重定向 3 页，剩余 132 页缺同版正文、28 页修订归属冲突。[统一判据与十万条负载](ADMISSION_AND_SCALE29.md)记录了[最后一次全表核验](results/check_union29_092.json)和[配额影响](results/closing_review29_092.json)。1,625 页保留为增补建议，未冻结总体、未抽页。本轮后台任务已正常退出。

## 12 月 29 日 12 时检查点

**12 月 29 日 12 时后，[统一工作负载](grow29/README.md)累计 101,716 条，已完成[双机签收](results/grow29_storage.json)。** [期初准入与规模扩展记录](ADMISSION_AND_SCALE29.md)说明[前 74 卷](results/extended_check29.json)中原有 236 页的去向、[1,625 页试补](results/admit_open29.json)及[原名单反查](results/inside_path29.json)。按实际 SQL 调用和绑定，[全步骤分析](results/stability29_steps_grow29.json)发现 3,369 条请求与更早到达的其他用户、其他业务意图共享计算，增长榜以外有 472 条。未测缓存收益，尚未抽样。

运行 `python -B -S status_parallel29.py` 查看最近签收和实时进度。[复验与恢复](RUNBOOK.md)区分主流程、补充身份检查、全表连接和负载归档。以下旧版仅供追溯。

## 12 月 29 日 11 时检查点

**12 月 29 日 11 时 46 分，[289 个月的父链补查](results/stable_identity29_parents.json)已[双机签收](results/stable_parents29_storage.json)。** 1,329 个名册稳定页中，1,237 页的父修订也在同一页号下，其中包括 1,221 个年度同版正文缺失页。其余 92 个异号争议的父修订都跟随事件表所记的另一页号。不能仅凭名称相同或两期名册稳定消除这些争议。早期事件分区沿用已存清单核对大小与修改时间，没有重新计算全量分区摘要。原名单内的[前十卷补查](results/opening_late29_010.json)还剩 236 页待核。

**12 月 29 日，统一开发负载已扩至 [58,630 条请求](results/track29_w12/summary.json)，[双机回读](results/track29_w12_storage.json)通过。** 参见[期初补查、历史身份与跨期业务请求](IDENTITY_AND_TRACKING29.md)、[业务触发规则](track/README.md)及[重复计算核验](results/track29_overlap.json)。开发负载和百万页分层抽样分别记录，尚未抽样。

原名单内 431 页的完整修订补查正在运行。[累计签收指针](results/history_checkpoint_late29_progress.json)的 report 字段对应最新双机复核版本。[原名单外 3,869 页](results/identity_matrix29.json)全部完成逐页诊断，[1,618 页的分层试算](results/identity_heat29.json)尚未改变总体。运行 `python -B -S status_late29.py` 查看原件、解码、签收和负载的独立进度。异常恢复见[续跑记录](RUNBOOK.md)。

## 本日早先的检查点

**11 时 09 分，本轮补查队列已全部结束。** [原名单外的 3,869 页](results/queue_review29.json)已[双机回读](results/queue_review29_storage.json)。其中 1,329 页的一月正文与同批修订摘要全部一致，只有 12 页与月度事件逐字段相符。625 页已回放事件，另 1,915 页维持先前分类。没有据此把任何页号直接并入原候选。

**12 月 29 日 11 时 06 分，[二月补证](results/opening_feb29.json)已通过[双机回读和 75 层复算](results/opening_feb29_storage.json)。** 在固定的 6,945,523 个期初候选中，6,944,613 页有普通正文证据，479 页有重定向证据，431 页待核实。[分层统计](results/opening_roles29.json)显示，热度未定层集中了 272 个待核页。尚未抽样，不据此替换样本。另有 3,869 页在原候选外，单独核查。[证据、差异与讨论记录](OPENING_CHECKPOINT29.md) · [续跑说明](RUNBOOK.md) · 本地查询 `python -B build_status29.py`。

**[第 15 版业务目录](continuation/README.md)已[双机签收](results/continuation_distribution.json)。** 共 111 份业务 SQL、32 条可选续查路径，新增跟踪原榜单页面访问增量和公司营运资本的两项跨期计算。原 50,101 条请求仍实际调用 74 份 SQL，未变更缓存实验。

## 此前的检查点

**12 月 29 日，年度归档余下 339 份已全部解码，补查与新增 SQL 并行。** [逐页核对](results/tail_frame29.json)在原 6,945,523 个候选中新增 160,959 份期初正文证据，合计 6,911,170 页，占 99.51%。该数未计后续一月补查。[服务器复核](results/tail_frame29_storage.json)对齐了原缺口 195,312 页的版本与热度记录。43 个拆分页仍保留历史异常，[观察窗口回放](results/tail_window3108.json)分开报告。两个双名册对象已找到[独立事件旁证](results/tail_two_rosters29.json)，未改写初核结论。

一月补查以 30,997 页为目标，查看[正文核验](results/jan_verification29_progress.json)、[两机存储](results/jan_storage29_progress.json)、[与原候选对账](results/jan_reconcile29_progress.json)和[月度事件归属核验](results/jan_ownership29_progress.json)。运行 `python -B jan_status29.py` 可读进度和下载耗时估计。[复建与续跑说明](RUNBOOK.md)记录进程与证据路径。正文可读、历史身份、全历史覆盖和抽样资格分别核验。百万页抽样仍关闭。

**[原有 50,101 条请求通过开发版离线核对](results/close_workload_v14.json)。** 业务目录第 14 版含 109 份查询，其中原请求使用 74 份。另行增加一份[原营运资本榜跨期留榜查询](continuation/finance/README.md)，1,086 次获权续查与独立计算相符，另有 51 次权限拒绝。[财报补充和离线核验结果已双机签收](results/continuation_finance_storage.json)。新增查询尚未并入原流，未据此变更缓存评测。

**12 月 29 日 08 时 57 分，余下 339 份原件已全部[通过摘要核验](results/tail_acquisition_progress.json)。** 后台继续解码与跨卷核验。1 月导出批次的[30,997 个待查对象](results/tail_index3108.json)均已定位，425 处缺少页面表标题旁证的情况已通过[修订和移动事件](results/tail_title_events3108.json)追查。首卷 9 个目标页的[正文核验](results/tail_snapshot_first3108.json)全部通过。其余仍需取回正文。

**2026 年 12 月 29 日，[第 3,108 包](results/history_checkpoint3108.json)已完成独立核验，后续 339 件归档已启动双机建设。** 原候选总体中正文核实 6,750,211 / 6,945,523 页，缺 195,312 页。[分卷进度](results/tail_stage_progress.json)、[跨卷及候选对照](results/tail_review3108.json)独立于旧总体。[分卷差集](results/tail_routes3108.json)最多涉及 156,069 个缺口，另 39,243 页由[旧格式分卷](results/tail_legacy3108.json)和[一月证据](results/tail_recovery3108.json)分别追查。已回读的[静态核验资料](results/tail_baseline3108_storage.json)与[续跑记录](RUNBOOK.md)可用于复核。尚未抽样，不能把初步对上版本的页数直接加到旧覆盖率。

**[业务目录第 14 版](results/duties_catalog.json)已[双机签收](results/duties_distribution.json)。** 新增一项[用原峰值榜进行同期访问量比较](duties/README.md)的业务计算，累计 109 份 SQL。[既有 50,101 条请求](results/duties_observations.json)保持原样。访问增量榜的 138 次可比次日复查中有 116 次已少了原页号。[定期看榜与跟踪原对象](../../design/research/定期看榜与跟踪原对象_职责和结案讨论记录_2026-12-29.md)记录职责、追问和交付讨论。新查询未参与原有缓存回放。

**[分端复查、连续两周复核与峰前双口径对照](followup/README.md)已通过[两机回读](results/followup_distribution.json)。** [业务目录](results/followup_catalog.json)共 108 份业务 SQL，含 29 条可选续查，并保存 156 名定期用户的既有回执统计。[用户职责与结案讨论](../../design/research/统一工作负载中的用户职责、观察事项与结案条件_讨论记录_2026-12-28.md)记录了两种参照令 60 个榜单位次中 18 个改变方向的实测结果。未改动已签收的 50,101 条请求，未按结果方向分配业务职责。

12 月 28 日 21 时，[双机归档](results/xml2916_months18_storage.json)至第 2,916 包，[独立复核](results/history_checkpoint2892.json)至第 2,892 包。期初正文 6,726,436 / 6,945,561，覆盖率 96.85%。固定名单未决 1,794，全部待核 3,861。之前的传输中断已自动恢复。

**12 月 28 日 20 时 45 分，[双机归档签收](results/xml2868_months18_storage.json)至第 2,868 包，[独立核验](results/history_checkpoint2844.json)至第 2,844 包。** [候选总体](results/review_status2844.json)核实期初正文 6,714,881 / 6,945,578 页，占 96.68%，尚缺 230,697 页。固定名单有 1,794 个未决页号，全量复核队列为 3,860 个，尚未开放抽样。其余历史进度按各条所列检查点理解。

**[续查原榜的小时分布、次周恢复和峰后第二周](revisit/README.md)已通过[两机回读](results/revisit_distribution.json)。** [统一入口](revisit/workflows.py)累计支持 105 份业务 SQL 和 26 条可选续查。[同一批请求的回执观察](results/revisit_observations.json)和[讨论记录](../../design/research/异常分析与跨期持续性复盘_业务触发与判官核验讨论记录_2026-12-28.md)区分了可见变化、用户追问和交班需求。四个到期窗口中，37 个次周出榜位置仍有 35 个低于各自的原基线。未改动原 50,101 条请求、缓存算法或论文，未生成模型报告。

**全站访问回落、峰后变化与年报取数核对已接入[统一业务入口](briefing/workflows.py)。** [累计 102 份业务 SQL 和 23 条可选续查](results/briefing_catalog.json)，既有 50,101 条请求的执行路径保持原样。[四项新增计算](briefing/README.md)中，访问回落榜用时中位数为 15.536 秒，端别核对为 5.660 秒，峰值前后七天比较为 4.370 秒。年报取数核对在本机对 1,929 个获权上下文实测，中位数为 34.32 毫秒。各项独立复算、[两机签收](results/briefing_distribution.json)及回读已完成。未加入自然语言报告，未测量新业务的缓存收益。

**单日访问突增、历史同期对照与持续编辑分析已接入[统一入口](seasonal/workflows.py)。** [业务定义和核验结果](seasonal/README.md)覆盖五个访问自然周、前四个同星期几和两段完整自然月。共增加五份查询，[目录](results/seasonal_catalog.json)累计 98 份业务 SQL、20 条可选续查。[双机发布索引](results/seasonal_distribution.json)已回读。只取榜单与按榜单续查分别执行，未改变既有 50,101 条请求的业务语义，未测量新增查询的缓存收益。

**历史正文队列已安排至第 3,108 包。** [运行说明](RUNBOOK.md)记录第 2,485～3,108 包的分配和核验程序。第 2,484 包的[基准缺口](results/coverage_risk2484.json)为 429,118 页，其中 38,887 个在已处理区间内无对应期初 XML 行。第 2,724 包的[总体复核](results/review_status2724.json)核实期初正文 6,674,063 / 6,945,709 页，占 96.09%，比第 2,508 包净增 135,891 页。固定名单仍有 1,794 个未决页号，全量复核队列为 3,851 个，未开放抽样。后续包的解码和存储签收不计入本次覆盖数。

**全站周增长榜与两种后续分析已在 gpu04 完成实测。** [业务设计与计时范围](longscan/README.md)覆盖 42 个历史日分区、598,106,145 行记录。二月可见的五个完整周对照窗口里，优化后的榜单中位用时 6.79 秒，客户端明细 2.95 秒，修订复核 62.90 毫秒。[三种复算结果](results/longscan_web/report.json)逐行吻合。另在本地完成 162,596 页观察名单的稳健增速与异常日期核查，以及年报比较数与上年原件的核对。共新增六份业务 SQL，[统一目录](results/longscan_catalog.json)累计 93 份，17 条可选续查。[双机签收](results/longscan_distribution.json)已回读。下面的 50,101 条请求和缓存数据仍对应原有 74 份查询。

**第 2,148 包[增量合并](results/remote_merge2148.json)及[分区复核](results/mergeaudit2148.json)已完成。** 第 1,908 包签收起十批平均每 24 包 445.48 秒。第 2,124 包[完整独立核验](results/history_checkpoint2124.json)中，暂定总体 6,946,773 页，期初正文核实 6,052,100 页，尚待覆盖 894,673 页，固定名单未决 1,794 个。[抽样许可仍关闭](results/review_status2124.json)。

**业务查询库已扩展到 87 份 SQL。** [统一入口与业务边界](relations/README.md)增加峰值与非峰值修订对比、引注变化后继核查、年度现金流核对及资产变化分解。四项在 5,596 个原单步上下文中完成核验，3,759 次实际进入第二步。[13 条可选路径的目录](results/relations_catalog.json)逐条对齐原先 50,101 条请求与双机轨迹，含 56 次百科重发补核。[双机签收](results/relations_distribution.json)已复核。下文缓存计时仍以原先 74 份查询为准。

**第 1,932～2,076 包连续七批远端增量合并已签收。** 从第 1,908 包签收起每 24 包平均 439.28 秒，末两批分别 451.12 秒、452.43 秒。[前五批等长对照](results/merge_observation_2028.json)显示每批平均签收间隔由 666.71 秒降至 434.33 秒，末包凭证齐备后由 327.42 秒降至 129.40 秒。旧队列最后一批线程数较少。另两个每机同为 12 线程的对照窗口对应的整批降幅为 29.82% 和 6.16%。[计时复核](merge_observation.py)区分了本机台账、远端处理、签收及异步核验，结果仅适用于这几段观测。

**第 2,052 包[独立核验](results/history_checkpoint2052.json)已完成。** 暂定总体 6,946,983 页中，期初正文核实 5,925,890 页，待覆盖 1,021,093 页。[相邻批次比对](results/guarddelta2052.json)确认此前已核实的正文没有回退。固定争议名单中页号 2,506,576 核实正文，5,527,610 因历史名册和后续归档的修订归属冲突转入待核，未决数增至 1,794。见[跨页号证据](results/page_review_2052.json)和[复核程序](audit_page_2052.py)。未进行正式抽样。

**三种管理算法已在两机上用同一份 50,101 条请求完成配对回放。** [复核与解释](policies/README.md)和[原始计时明细](policies/RESULTS.md)并列保留原始 SQL 和等价改写。修订相邻日分析的原执行计划放大了算法差距。等价改写后，在重算成本感知 GDSF 下增加工具缓存少调用 10.91%，累计处理时间下降 9.28%。相同联合池中相对基础 GDSF 只少 10 次调用，累计用时低 0.79%，第四周高 0.79%。[逐步来源](policies/ORIGINS.md)区分额外复用和补回整答命中。[双机签收](results/policy_distribution.json)对应两版各 672 个分段。

**原版计时勘误。** 签收报告中两处时间经过两次舍入。按[原始纳秒记录](results/policy_feb_v5/summary.json)直接保留两位小数，原 SQL 的联合 LRU 为 1,229.88 秒，基础 GDSF 仅整答为 1,210.43 秒。逐日明细和全部百分比均按原值计算，保持不变。

**新增四种业务关联。** [统一业务入口](affinity/README.md)合并前后九种分析路径，累计 83 份业务 SQL。新增的复修核查、缺测取证、现金覆盖排名和流动比率比较共通过 3,908 次后续复算，未插入本轮计时输入。以下为此前的建设与回放记录。

**两机已经在原有 50,101 条请求上测量最终回答缓存与工具结果缓存。** [实测和容量敏感性](cachebench/README.md)区分业务调用次数、累计处理时间与线上时延。相同 2 MiB 逻辑总容量下，工具层净减少 3,049 次业务 SQL。此前四种主要共享计算以外的 70 种工具合计多执行 156 次。[首轮复核结果](results/cache_feb_v5/summary.json)包含分日、分域和各工具的完整计数。

**业务扩展和历史补证另行冻结。** [业务契约与证据](continuity/README.md)含两种百科、三种财报后续分析及 15 份上期申报原件。保留首步排名时，原 144 条完全缺少金额差的请求均已恢复。[两机增量签收](results/continuity_distribution.json)不改写原有五万条请求及其比较基准。

**统一工作负载已扩至 50,101 条。** [本轮业务请求和重复计算分析](scale/README.md)覆盖 780 名实验用户、162,596 个观察页号及 20 家公司。[两机执行](results/scale_feb_v5/dual/summary.json)覆盖 74 份 SQL，原 11,626 条全部复现。[11 个规模点](results/scale_feb_v5/quality.json)来自同一个月的完整用户集合。37,600 条非空独立提问中有 2,805 条存在跨意图计算先例且无整项匹配，其中 1,656 条目标是多步分析。[两机签收](results/scale_feb_v5/distribution.json)已复核。未启用应用层缓存。

**首批正式远端增量合并已在第 1,932 包签收。** [增量合并回执](results/remote_merge1932.json)记录新增 358,747 个页号，分四区核对 54,482,639 个期初页号，缺行、多行、值差异均为零。[两机签收](results/xml1932_months18_storage.json)距离前批签收约 7 分 38 秒。仅一批不能推断稳定加速。[此前的三批对照](MERGE_TIMING.md)记录了计时边界。最新一份已读取的[第 1,908 包页面核验](results/review_status1908.json)中，正文已核实 5,643,630 页，待覆盖 1,303,808 页，固定争议集合尚有 1,793 个页号未决。尚未抽样。

**历史数据库排至第 2,484 包。** [接续和加速说明](RUNBOOK.md)及[启动核验](results/queue_start2484.json)对应本轮新增的 24 批、576 包。第 1,908 包之前沿用既有流程，后续改用远端增量合并。分别查[累计分卷](results/body_queue2484.json)、[联合清单](results/review_status.json)和各批独立核验。核验分卷、合并签收与正式抽样分别计数。

## 上一版统一工作负载

**上一版统一工作负载为 11,626 条。** [业务请求与执行说明](chain/README.md)记录 180 名实验用户、112,596 个观察页号及 20 家公司。新增五种依赖前序实际排名的查询。[双机复算](results/chain_feb_v4/dual/summary.json)执行 70 份不同 SQL 共 13,121 次，原 7,780 条全部复现。311 条完成榜单与后续取证，另有 3 条权限拒绝。[跨任务对照](results/chain_feb_v4/quality.json)和[两机签收](results/chain_feb_v4/distribution.json)均可复核。未启用应用层缓存，也未完成正式抽样。

**2 月统一数据集现已全部按业务时钟执行。** [开发版本与复核入口](live/README.md)沿用 7,780 个到达时刻，接入 10 份已补齐修订对的脚本和新增动态证据的 22 份脚本。65 份 SQL 在两机执行 8,600 次。页面清单覆盖 62,596 个互异页号，其中新增的 50,000 页只接入 20 份日窗查询。公司仍为 20 家，可选组合扩大到 45 组。[双机签收](results/live_feb_v3/distribution.json)与[跨任务复算](results/live_feb_v3/quality.json)均可核对。这一版本替换先前工作负载进行开发，不叠加请求计数。

**新报告中跨任务共享集中在访问增长。** 226 条独立双表需求中 18 条有其他任务先算过的同版本结果。编辑、缺测和分类三类均为零。[同一批请求的时间与结果对照](results/live_feb_v3/transitions.json)展示了查询窗口变化后答案改变与修订发生后榜单不变两种现象。未开启缓存，尚未验证系统收益。

**历史库运行**　[恢复经过](RUNBOOK.md)、[分批速度分析](SPEED_20261228.md)与[远端增量合并核验](INCREMENTAL_PROOF.md)分别记录核验程序、可持续吞吐和后续暂存需求。进度看[联合清单](results/review_status.json)及[分卷签收](results/body_queue1908.json)。

## 前序开发版本与运行记录

**统一负载的业务扩充已经通过双机核验。** [本轮说明](expanded/README.md)与[中文请求及结果样例](results/expanded_feb_v2/examples.md)对应同一批 7,780 条中英文请求。沿用原用户、时序和会话，覆盖全部 65 份 SQL、7 组页面范围、6 组公司范围。33 份脚本按日或按到达时的可见记录执行，另 32 份明确查询期初历史状态。两个领域分别在 gpu04、gpu05 运行，8,366 次 SQL、86 条拒绝、502 条空返回均与本机一致。[两机存储回执](results/expanded_feb_v2/distribution.json)列出文件和摘要。正式抽样、模型自主执行和缓存收益均未计入。

**保留自然重复的核验。** [同一租户内不同用户的独立需求](results/expanded_feb_v2/requests_audit.json)中，1,701 条有相同完整需求先例，其中 1,012 条为固定期初任务。另有 213 条只在工具计算层找到先例，全部来自财报。[重复计算变化分解](results/expanded_feb_v2/observations.json)将统计窗口移动与组内业务数据更新分开。用户与时序为规则生成，不能据此估计线上命中率。

**按日滚动的补充能力。** 补齐 1 月 31 日的 31 条父子修订证据后，另有 10 份 SQL 通过[滚动执行核验](rolling_inputs/README.md)，原有期初问题与结果保持不变。[四组可复核案例](expanded/案例核对.md)展示同一需求、共享工具调用和有更新时结果是否变化的区别。

**后台队列排至第 1,908 包。** 第 1,333～1,356 包的[双机原件复核](results/queue_launch1908.json)与[分卷存储回执](results/xml1356_months18_storage.json)已经完成。[第 1,356 包联合清单](results/review_status1356.json)有 6,949,498 个候选，其中 4,470,623 页核对正文，覆盖 64.33%，较上批净增 64,578 页。固定争议名单仍有 1,801 项未定，各类队列共 3,054 项。百万页尚未抽样。分卷签收看[后台队列](results/body_queue1908.json)，正文覆盖与未定身份看[最新联合清单](results/review_status.json)，两者分别更新。保留两机实际存放和余量核验，不设额外总量上限。见[运行说明](RUNBOOK.md)。

**首版统一请求已贯通**　[65 份业务查询及输入输出目录](business/SQL目录.md)中 13 份接入[首版统一负载](unified/README.md)。[2 月 7,780 条中英文请求](results/unified_feb_v1/manifest.json)基于真实业务数据和构造的用户行为，已在本机与两台服务器按同一顺序执行。[逐项复核](results/unified_feb_v1/quality.json)一致。返回非空 7,268 条、空集 426 条、权限拒绝 86 条，访问拒绝未执行 SQL。仅核验开发范围内的确定性业务计算。详见[样例](results/unified_feb_v1/examples.md)及[分布式存储回执](results/unified_feb_v1/distribution.json)。

**第 924 包**　[期初联合清单](results/review_status924.json)共 6,951,663 页，已核 3,090,188 页，原争议名单中仍有 1,806 个未定，全队列有 2,780 项，尚未正式抽样。[后台队列](results/body_queue1332.json)已安排至第 1,332 包。第 924 包身份复核进程在延迟导入时异常退出，确认进程终止后按已有回执恢复并发布清单。已取消两机合计容量上限，保持分机存放和磁盘余量核验。现行规则与后台进程见[运行说明](RUNBOOK.md)。

**第 756 包**　[期初联合清单](results/review_status756.json)共 6,952,607 页，已核正文 2,441,126 页（35.11%），较上批净增 98,483 页。[固定的 1,809 个争议页号](DISPUTE_TRACE.md)无人进出，8 页有新记录。所有复核队列共有 2,663 项。按[抽样预览](results/sample_coverage756.json)，若现在从候选中抽取百万页，预计约 64.89 万页仍缺已核正文。尚未抽样。新增 [8 份财报 SQL](business/FILINGS.md)，两领域累计 65 份脚本。详见[双机 750 GB 常驻方案](RETENTION_750.md)、[连续四批实际耗时](BALANCE_750.md)、[第 756 包复核](results/history_checkpoint756.json)和[后台续跑说明](RUNBOOK.md)。

**第 732 包**　双机签收和[逐行合并检查](results/mergeaudit732.json)通过。[期初联合清单](results/review_status732.json)含 6,952,762 页，2,342,643 页已核正文（33.69%），原争议名单中还有 1,809 个页号未定。每批的[签收时间](results/receipt_timing732.json)和[页面身份及正文核验](results/review_status.json)分开统计。当前以[两机合计 750 GB 的规划](BALANCE_750.md)为准，较早记录中的容量上限已被替代。

**第 708 包及后续**　[期初联合清单](results/review_status708.json)含 6,952,967 页，2,268,010 页已核正文（32.62%）。原 2,348 个争议页号中仍有 1,811 个未定。已启动[接续到第 1,044 包的队列](results/body_queue1044.json)。[两机存储与加速记录](BALANCE_750.md)按最新 750 GB 总上限执行，保留各批实际耗时和检查边界。[业务 SQL](business/REVISIONS.md)累计 57 份。续跑前读[运行说明](RUNBOOK.md)。

**第 660 包及后续**　[期初候选](results/review_status660.json)共 6,953,203 页，已核正文 2,114,841 页（30.42%），净增 83,871 页。原争议名单中仍有 1,813 个页号未定。每机最多同时解码 4 包，解码期间预取下一批。已补回 8 份滞留的本机回执，[第 637～660 包独立复核](results/receipt_audit637_660.json)全部通过。[加速记录与常驻容量规划](ACCELERATION.md)按两台服务器合计 500 GB 执行。分卷进度见[当前队列](results/body_queue900.json)，页面覆盖看[最新联合清单](results/review_status.json)。

**第 636 包及后续**　[期初候选](results/review_status636.json)共 6,953,371 页，已核正文 2,030,970 页（29.21%）。新增 93,155 页通过，原 2,348 个争议页号中仍有 1,813 个未定。[缺项追查与工期测算](CHECKPOINT_636.md)说明 914 个原缺项、2 个新增缺项与 52 个异号版本的取证范围。已从 1 月归档取回 52 条正文，未改变抽样资格。[新增八份业务 SQL](business/AUDIENCE.md)，累计 49 份。双机[分卷队列](results/body_queue900.json)已安排到第 900 包，任务入口见[续跑说明](RUNBOOK.md)。

**第 612 包及后续**　[期初候选](results/review_status612.json)共 6,953,542 页，已核正文 1,937,815 页（27.87%），比第 564 包净增 197,227 页。全量合并曾因内存不足中断，改用增量合并与分区查重后，[旧索引逐行核对及新增页号核验](results/mergeaudit612.json)通过。[历史争议与补充复核](LIFECYCLE_588.md)分别追踪原名单和全队列。[百万页分层覆盖预估](results/sample_coverage612.json)显示，若现在按层等概率抽取，预计约 72.13 万页缺少已核正文，尚未抽样。新增[八条链接与分类分析 SQL](business/RELATIONS.md)。下一批见[第 613～636 包回执](results/ranges_613_636_progress.json)和[双机队列](results/body_queue756.json)。

**第 564 包及后续**　[期初候选](results/review_status564.json)共 6,953,823 页，1,740,588 页已核正文。对 [2,514 个待复核页号和热度层覆盖](QUEUE_REVIEW_564.md)逐项复核，保留历史身份未定项。新增[八条滚动窗口 SQL 核验](business/ROLLING.md)。[第 565～588 包分卷回执汇总](results/ranges_565_588_progress.json)与[双机队列](results/body_queue756.json)反映分卷进度，候选变动以[最新联合清单](results/review_status.json)为准。

**第 540 包及后续**　[联合清单](results/review_status540.json)含 6,954,402 个候选，1,637,570 个已核正文，5,316,832 个待覆盖。原 2,348 个争议页号中仍有 1,819 个身份未定。全队列待复核 2,506 个，两种统计范围有重叠。75 层配额仅供预览，尚未抽样。[双机队列至第 756 包](results/body_queue756.json) · [后续分卷安排](results/route_coverage540.json) · [97 天访问分区](results/calendar_days.json) · [2 月逐次更新与 SQL 复算](business/DEPENDENCIES.md)。

**第 444 包及后续**　[访问缺项与跨页归属核验、25 份 SQL 进度](business/OBSERVATION.md) · [第 444 包联合清单](results/review_status444.json) · [最新核准统计](results/review_status.json) · [正文队列至第 612 包](results/body_queue612.json) · [取证次序](results/route_coverage420.json)。联合核验通过的页数、已解码分卷、仅完成源文件下载的分卷单列。未抽样。

**第二阶段并行建设**　[五类业务预写 SQL 与历史核验](business/README.md) · [第 420 包清单](results/review_status420.json) · [289 个月跨页号复查](results/globalparents420.json)。首批 11 条 SQL 已实跑并复算，未作正式验收。第 420 包之后的进度按下方动态核准统计读取。

**当前建设入口**　[289 个月与第 324 包交叉核验](FULL_HISTORY_CHECK.md) · [核准统计](results/review_status.json) · [正文队列](results/body_queue468.json) · [历史事件迁移](results/history289_events_progress.json) · [父修订与孤立创建](results/archive_links_progress.json) · [复建与续跑](RUNBOOK.md)。抽样总体以排除复核后的联合清单为准。正文队列只报告处理进度。

**第 276 包历史入口**　[孤立建页、修订链与第 276 包复核](CREATION_AND_CHAIN.md) · [第 276 包分层试算](results/childguard276_preview.csv) · [跨月父修订查找](results/parent_months252_progress.json)。身份未定数量读取 fixed_2348，原批次后续进展读取 original_1909。尚未正式抽样。

**第 252 包历史入口**　[跨页修订复核](JANUARY_BRIDGE.md) · [最新候选和未定队列](results/guarded_status.json) · [三类待核页号去重](results/queues252.json) · [正文分卷进度](results/body_queue.json) · [第 252 包分层试算](results/childguard252_preview.csv) · [复建与续跑](RUNBOOK.md)。尚未抽样。以 guarded_status 的 continuous、additional 和 preview_csv 确定同一版本的总体、已核验正文和配额。分卷进度单列尚未完成总体验证的包。

[期初身份和访问日期复核](IDENTITY_REVIEW.md) · [跨页检查前的中间清单](results/exposure_status.json) · [第 229～252 包回执跟踪](results/identity_status.json)。

[原 2,994 个争议页与新建页复核](DISPUTE_RECHECK.md) · [校正前的中间清单](results/reframe_status.json) · [第 180 包及两份补充分卷的分层明细](results/reframe180_preview.csv)。

[全量索引与期初身份核验](FULL_INDEX_AUDIT.md) · [仅连续批次的进度](results/adjusted_status.json) · [主空间索引](results/snapshot_storage.json) · [原件迁移](results/jan_stubs_storage.json)。

[第 132 包初核与访问热度对照](REVISION_OWNERS_AND_ACTIVITY.md)及[原进度汇总](results/phase2_status.json)采用调整前口径。

[第 108 包完整 60 日统计与百万页配额试算](WINDOW_AND_STRATA.md) · [当时的分层明细](results/strata108_preview.csv)。

[4,994 页复核与 12 月名册](HELD_IDENTITY.md)保留第 84 包的证据。[逐日复算](results/scopeDays72.json)为第 72 包基准，不能与第 108 包对齐后的汇总直接相加。

**前一轮**　[争议页号追查、历史正文与热度分层](DISPUTES_AND_HEAT.md) · [68 包进度](results/revised_progress.json) · [七日稳定性核验](results/heatReceipt07.json)。第一轮争议页中，39,071 页回到正文核验队列，4,402 页暂列范围外，4,994 页保留争议。首批 68 包核对后，热度诊断覆盖 6,969,757 个候选。

[期初页面存续与正文交叉核验](OPENING_HISTORY.md)保留第一轮结果。7,570,916 个待查页号已逐页归类，两份名册已全部上传。[前 60 包正文](results/xml60_months18.json) · [第 61 至 84 包](results/ranges_061_084_progress.json) · [期初前 60 天下载与入库](results/traffic_before_opening.json) · [日分区迁移](results/prior_storage.json) · [严格标题核验](results/priorHistory01.json) · [目标页号复算](results/idViews01.json)。各阶段按自身时间戳和实际回执计数。[原进度汇总](results/frame_progress.json)中的旧布尔字段不能代表新增核验已完成。

**抽样总体的最新核验**　[18 个月回溯、完整名册与跨日版本核验](FRAME_AUDIT.md)记录 6,999,913 个结构候选，以及 1,168,760 个仍不在事件表中的 1 月正文页。两份页面表均已通过[整表检查](results/roster_audit.json)。[待查页号并集及按正文大小的覆盖偏差](results/opening_union.json)已经生成。[前 36 包回执](results/body_receipts.json)与[后续 24 包回执](results/range_receipts.json)按实际验收统计。原始日志保留已恢复的连接中断。

**百万页抽样与双机存储**　[年度抽样总体与三维分层](SAMPLING.md)记录 6,012,135 个结构候选、缺口和抽样前置条件。正式配额只含期初普通正文。[gpu04 与 gpu05](GPU04.md)按同一路径分片保存历史库。[页面身份](IDENTITY.md)保留九个月检查点与真实修订回放。

[基础任务](results/health.json) · [期初访问量](results/traffic_before_opening.json) · [12 个新增归档回读](results/node_shards.json) · [下一批 24 包](results/next_archive_progress.json)

[双机首批核验](results/storage_verified.json) · [新增结构分区迁移](results/partition_transfer.json)

**最新进展**　[连续七日的跨源核对和期初总体分析](COVERAGE.md)已将修订、标题与用户访问量关联。新检查点使用 2 月 17—23 日的访问量，旧检查点仍固定三天。[后台核查](results/health.json)覆盖下载、解析、重复键、每日关联、前史、逐月摘要和跨月归并，另见[复建与续跑](RUNBOOK.md)。

**首个只读版本已通过时间边界、正文血缘、年报切换、依赖核验和权限撤销检查。第二阶段仍在建设。** 计划见[已批准方案](https://chatgpt.com/space/page_297075f3e6748191b38e3118dad28b60)与[第一阶段日历及缺口](../unified_timeline/README.md)。所有材料服务同一个按 UTC 排序的数据集。这里的版本是建设检查点，不单独生成评测集。

[首版核验](results/first_verified.json) · [输入分区](results/first_parts.csv) · [更新前后计算对照](results/first_pairs.json) · [后台进度](results/progress.json) · [复建与续跑](RUNBOOK.md)

## 数据能支持什么判断

**同一页发生编辑，不同计算的答案可能各自变化。** 例如英文站页号 75943411 在 2025 年 2 月 1 日 00:01:01 和 00:01:36 产生的两次修订，正文摘要不同，源文中均有 3 个 `ref` 起始标签，识别出的链接和分类合计由 15 处变成 14 处。使用同一个旧版本回答这两项统计，前者数值仍对，后者数值已经变化。源文页号、修订编号、时间、父版本、长度和摘要均已回查。

为检查这种差异在现有材料中是否只出现一次，[计算程序](observe.py)遍历了两份选定归档中 35 天内通过比对的 8,572 条修订。保留父版本可在 97 天内找回、父子时间严格递增、同页同名、主命名空间、两版非空、截至子版本未观察到迁移等复杂生命周期事件的 3,940 对，覆盖 932 页。逐对比较标签数量和显式链接、分类的目标多重集，保留重复目标，忽略位置。

| 父子修订的变化 | 目标多重集相同 | 目标多重集不同 |
|---|---:|---:|
| 引用标签数相同 | 2,299 | 1,123 |
| 引用标签数不同 | 166 | 352 |

两项均相同的 2,299 对中有 11 对连正文内容也相同。两份归档按本地可用性选取，覆盖范围偏斜。该表只检查业务计算可能遇到的变化，不代表全站分布，也没有使用请求时间、缓存容量或命中情况。没有按变化类型筛选今后的请求或设定复用比例。3 月复核周参与了数据质量检查，不能声称这些源数据从未查看。

这决定了后续如何保留证据。

- **异构缓存与局部重计算**　保留实际读取版本、来源和参数。版本变化可以触发复核。只有在相同到达快照下重新计算相同业务定义，才能判定某次旧结果是否仍然适用。复用可靠性、最终交付正确性分别计分。
- **智能体资源管理研究**　保留实际访问的分区、正文和计算步骤，供后续记录扫描量、工具等待和资源占用。本轮入库耗时不代表线上工具时延，未人为增加等待时间。
- **多租户研究**　同一份数据复用实验访问策略。已测试域级部分共享及权限收回，尚未建设真实轨迹校准的租户负载。跨租户复用仍需逐次证明权限和数据范围等价。

## 首次冻结的范围

| 内容 | 已核验材料 | 当前边界 |
|---|---|---|
| 英文站历史 | 2024-12-01 至 2025-03-07 共 97 天，20,890,557 条页面与修订事件，其中修订 18,859,083 条 | 保留事件时标题和命名空间。与第一阶段总事件数的差额来自用户等其他事件。35 天请求窗口有 6,195,726 条修订 |
| 正文 | 两个归档截至 3 月 8 日以前有 496,745 条通过校验的修订，含空文。97 天内 28,524 条中 28,485 条通过事件比对，分布在 7,851 个页号上 | 97 天内另有 39 条缺文。两包截至截止时共有 653 条缺失、2,748 条长度或摘要不符，均不按空文计。全时段保存在 gpu05，窗口内本地去重后 26,615 份，原始 UTF-8 共 993,313,316 字节 |
| 显式关系 | 4,021,313 处链接、143,223 处分类、1,809,614 个源文引用起始标签 | 计数按修订累加。排除注释及部分 nowiki，规则见 [xml_linux.py](xml_linux.py)。不代表唯一引用、渲染后图、已解析的目标页或模板展开结果 |
| 用户访问量 | 固定 2 月 19、20、21 日，45,394,165 行，749,906,797 次访问，逐行校验各小时之和 | 缺有效页号的访问 27,769,854 次，保留在站点总量中。日文件自带小时信息，不再叠加小时档案。访问记录不作为智能体请求计数 |
| [财报](results/financial_load.csv) | 20 家公司 40 份 10-K 原件、4 条修正元数据、132 题的 141 处证据定位。79,668 个非分数数值标签中，29,641 个简单可解析，46,839 个有维度，余下 3,188 个另记 | 相同申报、标签、期间和单位下得到 25,661 组取值唯一的简单事实。结论仅限当前解析器与样本。仅开放已限定的时点指标读取，尚未逐题复算或完成更正范围核查 |

### 共同时间轴与更新

[读取接口](service.py)只接受已登记的操作。请求固定库版本、租户和到达时刻。35 天窗口为 2 月 1 日至 3 月 8 日零点前。区间内的修订读取严格早于到达时刻，日文件和年报按计划在可读时刻生效。计划可读时间来自[第一阶段假设](../unified_timeline/README.md)，原站首次公开时刻未知。窗口开始时可见 20 份年报，结束时 34 份。

- 2 月 22 日零点 CBOE 可读最新年报切换，资产时点值从上期 7,487,500,000 美元换为本期 7,789,100,000 美元。此时仍拒绝读取 2 月 21 日访问量。2 月 23 日零点该日访问量放行。两次发布互不误伤对方的未变依赖。MO 涉及尚待审查的修正时，接口拒绝回答。
- [六次本机通知记录](results/first_notifications.csv)使用独立 SQLite 读写连接、异步线程和回环 UDP。一次特意先查已提交版本再取通知，成功识别旧页面依赖，该次计时包含主动查询。仅验证流程，不估计生产延迟。通知按全局版本提示，调用者主动复核报告、页面、日或已闭合窗口。尚未接入跨机持续事件流。
- 三个实验租户按权限表读取，权限收回后复核失败。直接访问数据库文件属于受信的离线核查，不能把该接口测试当成数据库级隔离验证。

## 扩大覆盖时的验收条件

1. **先把未活跃页面放回候选总体。** 向前取 2001 年 1 月至 2024 年 11 月共 287 个月的事件，与已有 12 月和次年 1 月共同构造期初状态。[已处理月份示例](results/frame_examples.csv)中，2025 年 1 月有 3,079,966 个正页号，其中 118,881 个有创建之外的页面变动。月末保留最后一秒内全部并列记录。创建时间晚于事件的情况也出现于[更早的月份](results/earlier_examples.csv)。不得依靠导出日标题、未来创建时间或文件顺序替代历史身份。按页跨月归并、迁移删除恢复、同名冲突、重定向和缺号处理完成前，不发布百万页抽样名单。
2. **核验重复键与跨源关系。** 逐日检查标题、页号和访问端组合，疑似重复项保留原行，未解决前不得用于完整排名。不能把局部可用的几天扩充成连续 60 日窗口。完整 97 日入库后再封存同一数据集的下一版本。
3. **再扩正文与任务。** 从期初总体分层随机抽取 100 万页，另记主题补充和按业务需要补齐的辅助页面。核对跨包父版本与缺文、正文检索及显式关系，按去重后的有效业务数据量验收百 GB 目标。独立核验财务口径和人工抽检仍待完成。后续先核验约百种预写计算结构，再生成语言和请求。确定性执行与智能体自主调用共用同一套输入。尚未发布工作负载或测量算法收益。
