# 双领域预写 SQL 执行契约

[业务意图与每行含义](intents.tsv)和[机器可读目录](catalog.json)逐项覆盖 65 份原 SQL。2026 年 12 月 28 日在 gpu04 以 DuckDB 1.4.3 核对了 12 份 Parquet 的 SHA-256，在内存加入授权表结构后，65 份 SQL 全部通过参数绑定和列描述。再以本地 DuckDB 2.0.1 按相同列定义建空表，用 128 组去重后的绑定示例复核原始列名、顺序及类型。核对过程没有生成业务请求或重复执行完整查询。计算正确性的依据仍是各条目的原始复算回执。业务意图由现有脚本和说明整理，仍需人工抽检。

## 谁能在什么时间调用

| 契约时间范围 | 数量 | 已核的计算边界 |
|---|---:|---|
| 期初固定快照 opening | 44 | 2025 年 2 月 1 日 UTC 零点。访问、修订统计日在 1 月 17～30 日内。后续到达的请求只能明确查这个历史快照 |
| 正文修订与换日 revision | 5 | [2 月逐次更新核验](../DEPENDENCIES.md)涵盖访问增量榜、排名后核验、筛选后排名、零显式引注长文榜、显式引注分档。按实际读表决定适用的更新 |
| 日初快照 daily | 8 | [2 月 28 个日初](../ROLLING.md)，每个日初 2 组参数。日间到达的请求可明确查询当日日初，不能自动冒充当前状态 |
| 年报 filings | 8 | [20 家公司 40 份原件](../FILINGS.md)，已复核 35 个日初和两次额外时点。访问权限另核拒绝路径 |

Wikimedia 使用[期初页段](../README.md)的 12,596 个候选，尚未接入百万页抽样。期初已知正文和完整观测的页面不能代替全体候选。滚动窗口以 UTC 到达快照所在日 D 为准，使用 [D−15, D−1) 或 [D−7, D−1)，前后半窗等长。访问统计日开始 48 小时后可读，同号同名缺测保留缺测。最新正文无法核验时保留未知。年报的可读时刻取接收后的首个 UTC 日初。两种延迟都是回放规则。

主键是相对 [business](../) 路径去掉 .sql 的字符串，例如 `growth_top`、`filings/working_capital`。每个条目独立保留一份原始查询，当前路径都是整条只读 SELECT。65 份文件不能直接计作 65 种已完成独立性和业务语义验收的结构。

## 计算边界

56 份保留独立计算，另 9 份既能原样独立执行，也可能自然接续前一个业务结果。以下接续关系只规定输入语义，执行器必须能直接消费前一步结果，才能据实记录分步调用。原版 SQL 自带排名，在它之前再调用一次排名不会省去自身的计算。

| 上游结果 | 有业务依据的接续 | 需要注意 |
|---|---|---|
| [访问增量排名](../growth_top.sql) | [榜内核验](../rank_then_check.sql)、[比较两期修订](../extended/leader_edits.sql)、[本地链接目标](../relations/leader_link_evidence.sql)、[峰值到修订的间隔](../audience/leader_edit_lag.sql)、[单日贡献](../audience/leader_impact.sql)、[同分类成员](../audience/leader_peers.sql)、[入链来源](../audience/leader_sources.sql) | 用同一授权、页段、版本、统计窗口、前 K 和并列规则。后两项仍须读取榜外成员。除榜内核验外，目前其余接续只验过期初快照 |
| [字节累计变动榜](../revisions/byte_turnover.sql) | [最大变动修订当日访问](../revisions/attention_on_change.sql) | 保持原榜顺序，最大变动并列时按修订时刻、修订号选择 |
| [营运资本榜](../filings/working_capital.sql) | [补充资产、负债和问题数](../filings/ranked_evidence.sql) | 必须保留申报号，不能仅按公司编号换成其他版本。补表字段不构成原文检索 |

[筛选后排名](../check_then_rank.sql)需要榜外候选，[移除逐日配对贡献后的榜单敏感性](../audience/leader_sensitivity.sql)需要全量重排。原前 K 不足以回答这两类问题。[窗口内父子比较](../extended/byte_changes.sql)和[历史直接父版本比较](../versions/revision_changes.sql)也不能互换。

## 读取约定

- `entries[id]` 包含业务意图 intent、行粒度 grain、单条执行方式 execution、可选上游 optional_followup、权限范围 scope 和时间范围 time_profile。
- `inputs` 含参数名、类型、含义。用 DuckDB 的命名参数绑定，仅传本条目声明的字段。示例以 ISO 日期和 UTC 时间字符串保存，实际执行前按类型转换。时钟和租户由可信执行端绑定。授权规则取自[财报与授权回执](../../results/filing_business_v1.json)的 report.rules。历史查询按当前到达时刻判权，权限拒绝单独记录。
- `outputs` 按位置保留 SQL 原始列名 sql_name、唯一外部名 name 与类型 type。资产变动与流动资产占比查询中前后期同名字段以 latest_ 和 prior_ 区分。不要直接按 SQL 列名转字典。大整数按原精度保存。order_by 是原 SQL 最外层排序表达式，可能涉及未投影列，只有单行汇总无排序。保留返回顺序、空集合、未知列值，单列统计未知与执行失败。
- `dependencies` 是 SQL 直接引用的关系，`source_files` 是套用时间范围后需要的事实文件，相对 gpu04 上的 `/data1/jgd/workplace/agent_trace_dataset/phase2_20261225`。原始文件包含多个时刻，执行前仍需按统一快照建立可见视图。授权表另从可信规则生成。文件级依赖不等于逐行失效范围。各条目的 checks 路径相对 dataset/history。
- `sql_sha256` 取原文件字节。历史核验脚本有的按统一换行后的 UTF-8 文本签收，构建时也核对该摘要。schema_sha256 固定[远端编译记录](schema.json)，source_sha256 固定输入原件，receipt_sha256 固定计算证据。

[可选参数及结果校验函数](contract.py)供调用方复用。bind 接受不含 tenant、clock 的业务参数，另传受信的租户、到达时刻 arrival、查询快照时刻 as_of 和授权规则 rules。两个时刻均为无时区 UTC datetime。check_rows 在序列化前检查原始列描述和非空值的类型。它们不执行 SQL、不建立历史视图，也不自行证明回答语义、排序、时效或某个新参数集的正确性。

## 复核办法

在本目录使用项目 Python 3.12 运行。构建脚本可读取原审计目录的 DuckDB 2.0.1。前两条命令只读本地，最后一条只读 gpu04 的指定分区，按共享服务器规范先核实名下资源。未请求 GPU。

```powershell
python -B build.py --check
python -B test_contract.py
python -B probe.py --remote-check
```

首次构建时，没有 schema.json 才能用 `probe.py --capture` 新建。没有 catalog.json 才能用 `build.py` 新建。已有文件只做比较，差异需先核查来源。当前核验仅约束这 65 份脚本，源文件或证据改变时会中止，不会静默更新。
