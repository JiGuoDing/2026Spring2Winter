# 同一批页面的分端变化、两周延续和峰前基线

[统一入口](workflows.py)新增三份业务 SQL。[目录](../results/followup_catalog.json)累计 108 份，登记路径 34 条，其中 29 条有可选续查。前版 31 条路径保持不变。[原来的 50,101 条请求](../results/scale_feb_v5/manifest.json)仍按原有 74 份 SQL 执行。未新增请求、设定用户职责、生成报告、调整缓存算法或测量复用收益。

## 新增计算的业务含义

前序输入只有历史榜单的周一起始日 `week_start`，不接受调用者传来的目标页号或判断标签。按实际到达时间核权，使用原榜对应的时点计算实际名单，不拿本期新榜代替原对象。观察对象为英文维基百科正日志页号，访问仅合计桌面网页和移动网页，不含应用端。未核验历史标题的页号不解释为特定文章，访问次数不等于读者人数。

| 询问内容 | 业务输入及结果 | 二月最早可查日与窗口数 | 续查中位数 |
|---|---|---|---:|
| [桌面和移动网页是否同时回升](sql/decline_channel_change.sql) | 入榜周与次周按端比较，保留两端各自的原基线与缺口 | 2 月 4 日，4 窗 | 9.243 秒 |
| [入榜后两周是否维持恢复，累计差额是多少](sql/decline_fortnight.sql) | 固定入榜页号，复盘紧接的两个完整周，输出逐日、周差、末尾连续达标天数及含入榜周的三周净差额 | 2 月 11 日，3 窗 | 10.802 秒 |
| [峰后第二周相对两种历史参照表现如何](sql/peak_context.sql) | 对每个原峰值日分别计算之前七日总量及前四个同星期几的中位数之和 | 2 月 11 日，3 窗 | 9.437 秒 |

计时为 gpu04 上每个有效窗口一次，三线程，SQL 执行至结果读完。未计入前序榜单、验签、传输、Python 复算时间。没有控制操作系统缓存或其他负载。回落批量测量读取前版已核验原榜，在动态入口重新执行原榜。峰值批次也重新执行原榜，分步计时。两类原始明细见[回落结果](../results/followup_decline/measurements.json)和[峰值结果](../results/followup_peak/measurements.json)。

## 口径与证据边界

1. 分端计算沿用[原榜](../briefing/sql/web_decline.sql)按两端合计日量排序、同值按日期升序的中间两日，不能两端分别另选日期。每端只在所选基线 14 天、入榜 7 天、次周 7 天各自齐全时给出对应值。两端齐全时合计须与[原次周核验](../results/revisit_recovery/measurements.json)一致。80 个位置涉及 46 个不同页号，10 个位置两端方向相反。总量回升的 14 个中，3 个有一端仍下降。未出现合计已达到原基线而某端仍未达到的情况。
2. 两周计算用上榜自然周结束后连续 14 天，保持入榜时的原基线。缺一天则对应周总量、相关差额、全期达标天数和尾段长度不报，完整另一周仍可用。三周累计净缺口为原周基线的三倍减三周总量，负数表示累计超出。60 个位置涉及 37 个页号，两周都达到周基线的有 1 个，仅第一周达到的有 1 个，仅第二周达到的有 0 个，两周都未达到的有 58 个。每周达标与弥补累计缺口分别记录。[回落汇总](../results/followup_decline/report.json)保留每窗、每列和全部计时。
3. 峰值计算排除峰值日，按星期几将峰后第 8 至 14 天与峰前 7 天、峰前 28 天的四次同星期几对齐。四日不齐则该日中位数未知，七个日基线齐全才给周基线。60 个位置的 420 个日基线齐全。第二周高于峰前七日的有 31 个，高于四周日中位数基线的有 49 个。18 个由低转高，反向 0 个，逐窗分别有 8、7、3 个改变方向。[峰前比较汇总](../results/followup_peak/report.json)记录旧口径和新口径。两种参照回答不同问题，不按结果挑选基线。
4. 采用[统一日历](../../unified_timeline/results/calendar.csv)假定日分区从 UTC 观测日开始 48 小时后才可读。以整张榜最后可能观测日判定。1 月 20 日至 26 日入榜后，2 月 4 日可查次周，2 月 11 日可查两个完整后续周。2 月 10 日至 16 日入榜后，3 月 4 日才有第二周全榜证据，二月内拒绝提前查询。三个新目标在二月分别有 25、18、18 个可用到达日。原榜与明细的可见时点、原榜版本、参与分区要分别保留。当前日档不可变，若引入迟到更正，必须重新核对原版本。
5. 所有 `twice_*` 字段均须除以 2。相邻榜单会重复同一页号，位次不能视为独立事件，更不能用这些比例生成目标请求频率。[只读回执统计](observations.py)在目录的 `observation` 字段中独立保存，不参与筛选业务计算。

## 复核与调用

在 `dataset/history` 执行。需要已有上游证据。首次采集仅在缺少本次签收的目录运行 `python -B -m followup.decline_run` 和 `python -B -m followup.peak_context --capture`。一次长连接中断后改按窗口分开读取，回落采集保留按输入摘要区分的已完成窗口，整批通过才写入测量结果。失败尝试未计入统计。

```powershell
python -B -X utf8 -m followup.decline
python -B -X utf8 -m followup.peak_context
python -B -X utf8 -m followup.catalog
python -B -X utf8 -m unittest followup.test_decline followup.test_observations followup.test_peak_context followup.test_workflows test_deliver_followup revisit.test_recovery revisit.test_observations revisit.test_return_visit test_deliver_revisit
python -B -X utf8 deliver_followup.py --dry-run
```

```python
from followup.workflows import request, execute
args = ("decline_fortnight", "web_page_ids", {"week_start": "2025-01-20"}, "2025-02-11T00:00:00Z", "beta")
question, binding = request(*args, language="zh")
result = execute(*args)
```

[两机签收](../results/followup_distribution.json)在回读后写入。gpu04 存回落续查证据，gpu05 存峰值证据。两端均保存同一业务目录、实现与来源索引，复核命令为 `python -B deliver_followup.py`。
