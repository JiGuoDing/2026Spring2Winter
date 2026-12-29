# 访问回落的小时分布、次周恢复和峰后第二周复盘

[统一业务入口](workflows.py)在[前版](../briefing/README.md)上增加三种续查。累计 105 份业务 SQL，31 条登记路径中有 26 条带续查。[本轮目录](../results/revisit_catalog.json)保留前版所有路径。50,101 条请求仍只使用原有 74 份查询。没有新增请求、模型输出或缓存回放。

## 业务问题与时间

请求参数只给原榜周一 `week_start`，按当次请求时间查租户权限，取原榜实际计算的页号、名次和峰值日。前端可以单查榜单。交付明细时重新按原日历计算榜单，不用新一周排名替换旧名单。按英文维基百科正日志页号合并桌面和移动网页记录，不含应用端。访问次数不代表独立读者人数，页号也不证明历史标题或页面存续。

| 业务问题 | 复核范围 | gpu04 续查用时中位数 |
|---|---|---:|
| [周内何时减少，其他时段是否抵消](sql/decline_hours.sql) | 5 个入榜周，100 个位置，55 个页号 | 11.929 秒 |
| [原榜的变化是否达到原基线](sql/decline_recovery.sql) | 4 个可复盘周，80 个位置，46 个页号 | 9.139 秒 |
| [峰后高访问是否延续至第二周](sql/return_visit.sql) | 3 个可复盘周，60 个位置，57 个页号 | 5.758 秒 |

各窗口各执行一次。计时从 SQL 执行至结果读取，排除榜单、文件哈希核对、SSH 和独立复算。三线程，未控制操作系统页缓存或其他作业。回落榜另测 5 次，中位 15.974 秒，峰值榜另测 3 次，中位 4.809 秒。各次原值见[回落明细](../results/revisit_recovery/measurements.json)和[峰后明细](../results/revisit_return/measurements.json)。窗口重叠，同页可多次上榜。不能以榜单位次估计全站或用户需求比例。

采用[统一日历](../../unified_timeline/results/calendar.csv)的假定可读时间，观测日 D 从 UTC 零点起满 48 小时才可读。按整个榜单最后一个可能观测日判定。首个原榜周为 1 月 20 日至 26 日，二月首个可查日为 2 月 1 日，次周核对于 2 月 4 日可读，峰后第二周于 2 月 11 日可读。2 月 17 日起的回落榜到 3 月 4 日才能核对次周，二月不提前查询。小时、次周和峰后第二周分别有 28、25 和 18 个可用到达日，均有中英文表达。可用日数不代表访问频率。

## 计算边界与复核

- [回落榜](../briefing/sql/web_decline.sql)以过去四个同星期几访问量的中位数为当日基线，要求连续 35 天每天有网页记录，周总量低于基线且至少五日低于对应基线。每周取减少量最大的 20 个页号。小时分解沿用每日总量居中的两天，同分按日期升序，将这两天同一小时取均值。168 个小时中分别累加减少量、增加量，两者之差须等于原周减少量。每个 UTC 日考察 22 个连续三小时段，按净减少量取最大值，同分取最早。38 个位置既有减少也有增加。
- 次周复核固定原基线，分别统计次周较原周增加的天数、达到原基线的天数。缺日留空，七日齐全才给总量和差额。80 个位置全部齐全，14 个周总量增加，其中 12 个仍低于原基线。两周的原始访问次数为整数，字段 `twice_*` 除以 2 后才是口径正确的数值。[独立复算](recovery_worker.py)从原始行还原逐日与逐小时分布，核对旧榜及两类 SQL 每个字段。[核验汇总](../results/revisit_recovery/report.json)覆盖 63 个不可变日分区。
- 峰后复核排除峰值日，以相同星期几对齐峰前七天、峰后第 1 至 7 天和第 8 至 14 天。单段齐全才给总量，一段不全不影响其他两段比较。[独立复算](return_worker.py)与前版峰后第一周再次核对。[60 个位置](../results/revisit_return/report.json)中第一周高于峰前 46 个，第二周高于峰前 31 个，两周均高于 29 个。9 个第二周总量低于峰前却有至少四个对应日高于峰前，1 个情况相反。
- [回执观察](../results/revisit_observations.json)只读统计既有请求。2,463 对显式追问中 6 对跨 UTC 日。4,086 对两日均获权的相邻定期请求里，1,334 对返回内容变化。内容比较保留业务单元格和行序，去除外层时钟、签名与计时。不能据此推断用户已经看过表格或需要写报告。

当前原榜快照和子查询的可读日、分区清单分别保存。若接入缓存，完整答案必须同时绑定原榜、续查窗口、数据版本和访问范围。此处未改动缓存键。当前只支持已签收、无回填的日分区，未来引入迟到修订时需固定原榜可见版本。

## 复核方式

在 `dataset/history` 下运行。已有文件只接受逐字节相同的结果。

```powershell
python -B -X utf8 -m revisit.recovery
python -B -X utf8 -m revisit.return_visit
python -B -X utf8 -m revisit.observations --check
python -B -X utf8 -m revisit.catalog
python -B -X utf8 -m unittest revisit.test_recovery revisit.test_return_visit revisit.test_observations test_deliver_revisit briefing.test_decline briefing.test_after test_deliver_briefing
python -B -X utf8 deliver_revisit.py --dry-run
```

新目录首次采集需要上游档案、签收和 gpu04 访问权。先运行 `python -B -m revisit.recovery_run`、`python -B -m revisit.recovery`、`python -B -m revisit.return_visit --capture` 和 `python -B -m revisit.observations --create`。回落证据分放 gpu04，峰后证据分放 gpu05，目录和回执观察两端各一份。[发布索引](../results/revisit_distribution.json)由两机回读后写入，运行 `python -B deliver_revisit.py` 可再次核对。

```python
from revisit.workflows import request, execute
args = ("decline_recovery", "web_page_ids", {"week_start": "2025-02-03"}, "2025-02-18T00:00:00Z", "beta")
question, private_binding = request(*args, language="zh")
result = execute(*args)
```
