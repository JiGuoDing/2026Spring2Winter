# 双领域业务计算与输入输出目录

共 65 份预写脚本。前两组的 13 份已用于[统一负载回放](../unified/README.md)。每项可独立执行。可选接续关系描述两项业务之间的联系，不能据此认定当前实现已共用中间结果。

以下列出 SQL 实际绑定字段和对外返回的有序列名。调用者只提供业务参数。租户、时钟、具体日期边界由执行端绑定。Wikimedia 脚本依赖执行器先鉴权。访问统计不补缺日，显式引注未知与零分开，财报金额使用原精度美元。字段类型、原始列名、业务含义和样例见[契约说明](catalog/README.md)与[机器可读目录](catalog/catalog.json)。

## 按请求到达时刻核验的 Wikimedia 业务（5 份）

2025 年 2 月日初与按时序施加正文更新后的状态，有窗口时按统一滚动规则。

### 筛选后上榜的页面 · [check_then_rank](check_then_rank.sql)

在两期逐日均有访问记录的页面中，先筛出后期修订次数达标且已确认显式引注为零的页面，再按访问增量取前 K。

- 绑定字段　`k` (INTEGER)、`min_edits` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`revisions` (BIGINT)
- 排序　`delta DESC, page_id`

### 访问增量榜页面 · [growth_top](growth_top.sql)

对两期逐日均有访问记录的页面，按后期访问总量减前期总量降序取前 K，同分按页号升序。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`prior_visits` (HUGEINT)、`recent_visits` (HUGEINT)、`delta` (HUGEINT)
- 排序　`delta DESC, page_id`

### 符合条件的页面 · [long_uncited](long_uncited.sql)

按源文长度降序列出达到字节下限且显式引注确认为零的前 K 页及修订号，排除未知项。

- 绑定字段　`k` (INTEGER)、`min_bytes` (INTEGER)
- 返回列　`page_id` (BIGINT)、`rev` (BIGINT)、`nbytes` (BIGINT)
- 排序　`nbytes DESC, page_id`

### 原访问增量榜页面 · [rank_then_check](rank_then_check.sql)

先从两期逐日观测完整页中取访问增量前 K，再按原榜逐页判定后期修订不足、引注未知、零引注或已有引注，优先判定修订不足。

- 绑定字段　`k` (INTEGER)、`min_edits` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`revisions` (BIGINT)、`ref_count` (INTEGER)、`outcome` (VARCHAR)
- 排序　`delta DESC, page_id`
- 可接续 [growth_top](growth_top.sql)　榜单内按近期修订次数与可核显式引注判定，保留所有原榜页及顺序

### 显式引注档 · [ref_distribution](ref_distribution.sql)

按显式引注次数统计页面数，分为未知、零、正数但低于阈值、达到或超过阈值，列出有页面的组。

- 绑定字段　`threshold` (INTEGER)
- 返回列　`band` (VARCHAR)、`page_count` (BIGINT)
- 排序　`band`

## 上市公司财报分析（8 份）

2025-02-01 至 2025-03-07 的 35 个 UTC 日初及两次边界核验，按到达时刻筛选可读年报和更正。

### 有可见年报的公司 · [filings/asset_changes](filings/asset_changes.sql)

按可见报告期比较最近两期总资产，保留只有一期、金额未知或修正待查的公司，缺任一金额则差额为空。

- 绑定字段　`clock` (TIMESTAMP)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`latest_period` (DATE)、`prior_period` (DATE)、`latest_held` (BOOLEAN)、`prior_held` (BOOLEAN)、`latest_assets` (HUGEINT)、`prior_assets` (HUGEINT)、`change_usd` (HUGEINT)
- 排序　`a.cik`

### 两期指标可比的公司 · [filings/current_share](filings/current_share.sql)

对最近两个可见报告期均有流动资产且总资产为正的公司，返回流动资产占比变化的分子和公共分母。

- 绑定字段　`clock` (TIMESTAMP)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`latest_period` (DATE)、`prior_period` (DATE)、`change_numerator` (HUGEINT)、`common_denominator` (HUGEINT)
- 排序　`a.cik`

### 有可见年报的公司 · [filings/latest_report](filings/latest_report.sql)

逐公司按报告期末、可读时刻、申报号降序取首份可见原件，列示修正待查状态。

- 绑定字段　`clock` (TIMESTAMP)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`symbol` (VARCHAR)、`period` (DATE)、`accession` (VARCHAR)、`ready` (TIMESTAMP)、`held` (BOOLEAN)
- 排序　`cik`

### 报告期末日 · [filings/period_coverage](filings/period_coverage.sql)

按报告期统计可见原件数、修正待查数、总资产及总负债各自可确定的件数和营运资本可计算的件数。

- 绑定字段　`clock` (TIMESTAMP)、`tenant` (VARCHAR)
- 返回列　`period` (DATE)、`reports` (BIGINT)、`pending_correction` (BIGINT)、`assets_known` (BIGINT)、`liabilities_known` (BIGINT)、`working_capital_known` (BIGINT)
- 排序　`period`

### 可读时刻与通知类别组合 · [filings/publication_batches](filings/publication_batches.sql)

统计最近指定天数内各批可读年报和修正的通知件数与不同公司数，起点不含、截止时刻含在内。

- 绑定字段　`clock` (TIMESTAMP)、`days` (INTEGER)、`tenant` (VARCHAR)
- 返回列　`ready` (TIMESTAMP)、`kind` (VARCHAR)、`notices` (BIGINT)、`companies` (BIGINT)
- 排序　`ready,kind`

### 有问题引用的可见申报原件 · [filings/question_versions](filings/question_versions.sql)

按问题引用的原申报号统计问题数、引用数及定位数，标出修正待查状态和该原件是否仍属公司最新可见期。

- 绑定字段　`clock` (TIMESTAMP)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`accession` (VARCHAR)、`held` (BOOLEAN)、`latest` (BOOLEAN)、`questions` (BIGINT)、`citations` (HUGEINT)、`located` (HUGEINT)
- 排序　`v.cik,v.accession`

### 营运资本榜上的申报原件 · [filings/ranked_evidence](filings/ranked_evidence.sql)

对指定期末营运资本前 K，按原榜补充同份原件的总资产、总负债和引用问题数，金额缺失保留空值且不影响排名。

- 绑定字段　`clock` (TIMESTAMP)、`k` (INTEGER)、`report_day` (DATE)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`accession` (VARCHAR)、`working_capital` (HUGEINT)、`assets` (HUGEINT)、`liabilities` (HUGEINT)、`questions_on_report` (BIGINT)
- 排序　`r.working_capital DESC,r.cik`
- 可接续 [filings/working_capital](filings/working_capital.sql)　按榜单申报号补资产、负债和问题数，未检索原文

### 营运资本榜上的申报原件 · [filings/working_capital](filings/working_capital.sql)

在指定期末两项流动指标均可确定的可见申报中，按流动资产减流动负债降序取前 K，允许负值，同分按公司编号升序。

- 绑定字段　`clock` (TIMESTAMP)、`k` (INTEGER)、`report_day` (DATE)、`tenant` (VARCHAR)
- 返回列　`cik` (VARCHAR)、`accession` (VARCHAR)、`current_assets` (HUGEINT)、`current_liabilities` (HUGEINT)、`working_capital` (HUGEINT)
- 排序　`working_capital DESC,cik`

## 明确查询日初快照的 Wikimedia 业务（8 份）

2025 年 2 月每日 UTC 日初，按日初的最新状态读取，有窗口时按统一滚动规则。

### 显式引注档 · [rolling/attention_by_refs](rolling/attention_by_refs.sql)

仅对逐日观测完整页按日初显式引注次数分档，汇总页数和访问总量，引注未知单列。

- 绑定字段　`start` (DATE)、`stop` (DATE)、`threshold` (INTEGER)
- 返回列　`band` (VARCHAR)、`pages` (BIGINT)、`visits` (HUGEINT)
- 排序　`band`

### 前后期观测天数组合 · [rolling/coverage_flow](rolling/coverage_flow.sql)

按前后两个半窗各自有访问记录的天数组合统计页数，保留两期均无记录的页面。

- 绑定字段　`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`earlier` (BIGINT)、`later` (BIGINT)、`pages` (BIGINT)
- 排序　`earlier,later`

### 页面的一段密集修订时段 · [rolling/edit_clusters](rolling/edit_clusters.sql)

将同页相邻间隔不超过一小时的修订合为连续时段，至少两次才计入，按修订数取前 K，同页可有多段。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`first_at` (VARCHAR)、`last_at` (VARCHAR)、`revisions` (BIGINT)
- 排序　`revisions DESC,page_id,first_at`

### 窗口内有修订的页面 · [rolling/edit_neighbors](rolling/edit_neighbors.sql)

比较窗口内首次匹配修订日前后各一自然日的访问量，越界或缺测的日期保留空值，任一缺失则差值为空。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`edit_day` (VARCHAR)、`prior_n` (BIGINT)、`later_n` (BIGINT)、`delta` (BIGINT)
- 排序　`p.page_id`

### 页面的最长上升区间 · [rolling/growth_streak](rolling/growth_streak.sql)

每页取访问量严格上升的最长连续区间，至少两天且包含首日，缺日或持平即中断，并列取最早段，再按天数取前 K 页。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`since_day` (VARCHAR)、`days_up` (BIGINT)
- 排序　`days_up DESC,page_id`

### 符合条件的页面 · [rolling/paired_rises](rolling/paired_rises.sql)

对两个等长半窗按日序配对，取每天均可比较且逐对增长的页面，按最小日增量、总增量降序取前 K。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`smallest_gain` (BIGINT)、`total_gain` (HUGEINT)
- 排序　`smallest_gain DESC,total_gain DESC,page_id`

### 逐日观测完整的页面 · [rolling/peak_overlap](rolling/peak_overlap.sql)

对逐日观测完整页统计所有并列访问峰值日数及其中有匹配修订的日数，同日多次修订只计一次。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`peak_days` (BIGINT)、`edited_peak_days` (BIGINT)
- 排序　`p.page_id`

### 进榜或出榜的页面 · [rolling/rank_turnover](rolling/rank_turnover.sql)

在两期逐日均有记录的同一组页面中分别按访问总量排名，列出进入或退出前 K 的页面及前后名次。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`before_rank` (BIGINT)、`after_rank` (BIGINT)
- 排序　`page_id`

## 明确查询期初快照的 Wikimedia 业务（44 份）

固定 2025-02-01 00:00 UTC，统计日子集限 [2025-01-17, 2025-01-31)。

### 显式分类 · [audience/fragile_categories](audience/fragile_categories.sql)

对完整观测成员数达标的分类，按净增量取前 K 个去掉最大贡献页后不再增长的正增长分类，并列贡献者取最小页号。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`target` (VARCHAR)、`comparable` (BIGINT)、`net` (HUGEINT)、`top_id` (BIGINT)、`residual` (HUGEINT)
- 排序　`net DESC,target`

### 前期或后期 · [audience/half_reach](audience/half_reach.sql)

在两期逐日观测完整页内分别计算覆盖该期一半访问总量的最少页数，总量为零时页数为空，无完整页时无行。

- 绑定字段　`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`half` (VARCHAR)、`total` (HUGEINT)、`pages_to_half` (BIGINT)
- 排序　`half`

### 访问增量榜页面 · [audience/leader_edit_lag](audience/leader_edit_lag.sql)

对完整观测页的访问增量前 K，求后期最早峰值日到该日起窗口内首次匹配修订日的天数，同日为零，未观察到则为空。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`peak_day` (DATE)、`lag_days` (BIGINT)
- 排序　`p.delta DESC,p.page_id`
- 可接续 [growth_top](growth_top.sql)　在榜单页上追加访问峰值至编辑的天数

### 访问增量榜页面 · [audience/leader_impact](audience/leader_impact.sql)

对完整观测页的访问增量前 K，按两期相同日序配对，报告最大单对增量、该对后期日期及剩余净增量，并列取最早日。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`peak_gain_day` (DATE)、`peak_gain` (BIGINT)、`remainder` (HUGEINT)
- 排序　`delta DESC,page_id`
- 可接续 [growth_top](growth_top.sql)　在榜单页上对齐逐日增量

### 访问增量榜页面 · [audience/leader_peers](audience/leader_peers.sql)

对完整观测页的访问增量前 K，统计同属任一显式分类的其他去重页数、可比页数与正增长页数，榜内页源文未知时三项均为空。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`linked_members` (BIGINT)、`comparable` (BIGINT)、`rising` (BIGINT)
- 排序　`l.delta DESC,l.page_id`
- 可接续 [growth_top](growth_top.sql)　从榜单页扩展到所有同分类成员，成员可在榜外

### 一对日期，以后期日标识 · [audience/leader_sensitivity](audience/leader_sensitivity.sql)

每次去掉两期同一日序的访问增量，在原全部完整观测页中重新取前 K，统计新榜长度及与原榜重合的页数。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`recent_day` (DATE)、`alternate_size` (BIGINT)、`retained` (BIGINT)
- 排序　`recent_day`

### 访问增量榜页面 · [audience/leader_sources](audience/leader_sources.sql)

对完整观测页的访问增量前 K，按标题匹配统计其他来源页数、可比来源页数及其后期访问总量，无可比来源页则总量为空。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`observed_origins` (BIGINT)、`comparable` (BIGINT)、`source_visits` (HUGEINT)
- 排序　`l.delta DESC,l.page_id`
- 可接续 [growth_top](growth_top.sql)　查指向榜单页的来源，来源可在榜外

### 访问份额增长榜页面 · [audience/share_gains](audience/share_gains.sql)

在两期逐日观测完整页中取访问份额正增长前 K，保留份额差的分子和公共分母，任一期访问总量为零则不排名。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`numerator` (HUGEINT)、`denominator` (HUGEINT)
- 排序　`numerator DESC,page_id`

### 显式分类 · [category_counts](category_counts.sql)

按样本内显式分类的不同成员页数降序取前 K，同页重复标记只计一次。

- 绑定字段　`k` (INTEGER)
- 返回列　`target` (VARCHAR)、`members` (BIGINT)
- 排序　`members DESC, target`

### 窗口内自然日 · [edit_days](edit_days.sql)

逐日统计样本内匹配修订的不同页数与修订次数，无修订的日期也列出零值。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`day_utc` (VARCHAR)、`pages_edited` (BIGINT)、`revisions` (BIGINT)
- 排序　`dt`

### 窗口内有修订的页面 · [extended/byte_changes](extended/byte_changes.sql)

仅匹配窗口内同页直接父修订，逐页汇总可比次数、缺项数、正向增加字节及净变化，无可比对时两项字节量为空。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`observed` (BIGINT)、`missing` (BIGINT)、`additions` (HUGEINT)、`net_change` (HUGEINT)
- 排序　`page_id`

### 无序分类对 · [extended/category_overlap](extended/category_overlap.sql)

找出共同成员页数达到下限的显式分类对，按共同页数取前 K，对内不分顺序。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)
- 返回列　`first_category` (VARCHAR)、`second_category` (VARCHAR)、`shared` (BIGINT)
- 排序　`shared DESC,first_category,second_category`

### 显式分类 · [extended/category_uncited](extended/category_uncited.sql)

在已识别且成员页数达标的显式分类中按零引注页数取前 K，同列成员总数及引注未知数。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)
- 返回列　`target` (VARCHAR)、`members` (BIGINT)、`uncited` (HUGEINT)、`unknown_count` (HUGEINT)
- 排序　`uncited DESC,members DESC,target`

### 自然日与匹配状态组合 · [extended/daily_coverage](extended/daily_coverage.sql)

逐日按访问记录匹配状态统计页数、同号同名访问总量及同名缺号访问总量，各项无已知值时保留空值。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`day` (VARCHAR)、`state` (VARCHAR)、`pages` (BIGINT)、`exact_total` (HUGEINT)、`no_id_total` (HUGEINT)
- 排序　`day_utc,state`

### 匹配状态 · [extended/edited_missing](extended/edited_missing.sql)

仅对当天有匹配修订的页面按访问记录匹配状态统计页日数与不同页数，同日多次修订只算一个页日。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`state` (VARCHAR)、`edited_days` (BIGINT)、`pages` (BIGINT)
- 排序　`state`

### 页面 · [extended/first_seen](extended/first_seen.sql)

按窗口内首次匹配修订的时间升序取前 K 页，附该页窗口内修订次数，不能据此确定建页时间。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`first_edit_utc` (VARCHAR)、`edits_in_window` (BIGINT)
- 排序　`first_edit_utc, page_id`

### 访问增量榜页面 · [extended/leader_edits](extended/leader_edits.sql)

对两期逐日观测完整页的访问增量前 K，按原榜报告前后两期的匹配修订次数，未见匹配修订计零。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`early_edits` (BIGINT)、`late_edits` (BIGINT)
- 排序　`l.delta DESC,l.page_id`
- 可接续 [growth_top](growth_top.sql)　在榜单页上追加两期修订次数

### 整个样本 · [extended/link_prefix](extended/link_prefix.sql)

对目标名具有指定前缀的显式链接统计出现次数、不同来源页数、目标名数及去重边数，无匹配仍返回一行零值。

- 绑定字段　`prefix` (VARCHAR)
- 返回列　`occurrences` (BIGINT)、`source_pages` (BIGINT)、`targets` (BIGINT)、`distinct_edges` (BIGINT)
- 排序　单行汇总

### 页面 · [extended/peak_day](extended/peak_day.sql)

在逐日观测完整的页面中按单日峰值取前 K，报告峰值日期、访问量与观测天数，峰值并列取最早日。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`peak_day` (VARCHAR)、`visits` (BIGINT)、`days_seen` (BIGINT)
- 排序　`visits DESC,page_id`

### 篇幅档 · [extended/ref_per_size](extended/ref_per_size.sql)

按字节阈值对页面分组，分别统计页数、引注已知页数及其显式引注和字节总量，未知引注不计入两项总量。

- 绑定字段　`min_bytes` (INTEGER)
- 返回列　`size_group` (VARCHAR)、`pages` (BIGINT)、`known_pages` (BIGINT)、`marks` (HUGEINT)、`known_bytes` (HUGEINT)
- 排序　`size_group`

### 显式分类 · [extended/singleton_categories](extended/singleton_categories.sql)

找出样本内恰有一个不同成员页的显式分类及该页页号，按分类名升序取前 K。

- 绑定字段　`k` (INTEGER)
- 返回列　`target` (VARCHAR)、`only_page` (BIGINT)
- 排序　`target`

### 页面的一段连续缺测区间 · [extended/unmatched_runs](extended/unmatched_runs.sql)

找出同号同名访问记录连续缺失且天数达标的区间，按长度降序取前 K，缺记录不作零访问处理。

- 绑定字段　`k` (INTEGER)、`min_days` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`start_day` (VARCHAR)、`span` (BIGINT)
- 排序　`span DESC,page_id,beginning`

### 修订 · [prefix_roots](prefix_roots.sql)

按时间列出指定标题前缀下父修订号为零的窗口内修订，不能据此确定首次建页。

- 绑定字段　`prefix` (VARCHAR)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`rev` (BIGINT)、`utc_time` (VARCHAR)
- 排序　`e.ts, p.page_id, e.rev`

### 显式分类 · [relations/category_exclusive](relations/category_exclusive.sql)

按成员页数下限筛选分类，再按仅属于该显式分类的成员页数取前 K，同页同分类去重。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)
- 返回列　`target` (VARCHAR)、`members` (BIGINT)、`exclusive_members` (HUGEINT)
- 排序　`exclusive_members DESC,members DESC,target`

### 链接目标匹配类别 · [relations/edge_reach](relations/edge_reach.sql)

按链接目标与样本页标题的精确匹配结果区分本页、其他已核或待核页、样本内无匹配，统计去重边数、来源页数与目标名数。

- 绑定字段　无需额外参数
- 返回列　`bucket` (VARCHAR)、`edges` (BIGINT)、`origins` (BIGINT)、`targets` (BIGINT)
- 排序　`bucket`

### 访问增量榜页面 · [relations/leader_link_evidence](relations/leader_link_evidence.sql)

对完整观测页的访问增量前 K，逐页统计不同链接目标名数与样本内其他同名页数，无法解析源文时保留空值。

- 绑定字段　`k` (INTEGER)、`split` (DATE)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`delta` (HUGEINT)、`names` (BIGINT)、`other_local_pages` (BIGINT)
- 排序　`l.delta DESC,l.page_id`
- 可接续 [growth_top](growth_top.sql)　查榜单页的显式链接及本地目标

### 无序页面对 · [relations/reciprocal_links](relations/reciprocal_links.sql)

在样本内按标题精确匹配显式链接，找出双向互链的不同页面，同一对只列一次。

- 绑定字段　无需额外参数
- 返回列　`a` (BIGINT)、`b` (BIGINT)
- 排序　`x.a,x.b`

### 链接目标名 · [relations/shared_targets](relations/shared_targets.sql)

按引用同一目标名的不同来源页数筛选，按来源页的显式分类并集大小取前 K，保留自指及无分类来源页。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)
- 返回列　`target` (VARCHAR)、`pages` (BIGINT)、`categories` (BIGINT)
- 排序　`categories DESC,s.pages DESC,s.target`

### 显式分类 · [relations/topic_edit_concentration](relations/topic_edit_concentration.sql)

按有修订的成员页数筛选显式分类，再按修订总数取前 K，同时列出成员数、修订成员数和单页最高修订次数。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`target` (VARCHAR)、`members` (BIGINT)、`edited_members` (BIGINT)、`revisions` (HUGEINT)、`most_on_one_page` (BIGINT)
- 排序　`revisions DESC,target`

### 显式分类 · [relations/topic_visits](relations/topic_visits.sql)

按逐日观测完整成员数筛选显式分类，再按这些成员的访问总量取前 K，同时列出全部成员数，多分类页可重复贡献。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`target` (VARCHAR)、`members` (BIGINT)、`complete_members` (BIGINT)、`matched_visits` (HUGEINT)
- 排序　`matched_visits DESC,target`

### 有序起终页面对 · [relations/two_hop_gap](relations/two_hop_gap.sql)

按样本内标题匹配显式链接，找出可经两跳到达且无同向直连的不同起终点，按中间页数降序取前 K。

- 绑定字段　`k` (INTEGER)
- 返回列　`a` (BIGINT)、`b` (BIGINT)、`intermediaries` (BIGINT)
- 排序　`intermediaries DESC,x.a,y.b`

### 符合条件的页面 · [repeat_edits](repeat_edits.sql)

列出窗口内有修订的不同日期数达到下限的页面，报告活跃天数和修订总次数。

- 绑定字段　`min_days` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`active_days` (BIGINT)、`revisions` (BIGINT)
- 排序　`active_days DESC, revisions DESC, page_id`

### 符合条件的页面 · [repeat_leaders](repeat_leaders.sql)

按每日有记录页的访问量取前 K，统计上榜天数达到下限的页面及其最高名次。

- 绑定字段　`k` (INTEGER)、`min_days` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`days_listed` (BIGINT)、`best_rank` (BIGINT)
- 排序　`days_listed DESC, best_rank, page_id`

### 字节累计变动榜页面 · [revisions/attention_on_change](revisions/attention_on_change.sql)

对字节累计变动量前 K 页，取绝对变化最大的单次修订及其当日访问量，并列取最早时间再取最小修订号，访问缺测保留空值。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`rev` (BIGINT)、`change_day` (DATE)、`db` (BIGINT)、`visits` (BIGINT)
- 排序　`p.movement DESC,p.page_id`
- 可接续 [revisions/byte_turnover](revisions/byte_turnover.sql)　对原排序页查询最大单次变动的修订及当日访问

### 字节累计变动榜页面 · [revisions/byte_turnover](revisions/byte_turnover.sql)

在窗口内至少两次修订且每次字节变化均已知的页面中，按变化绝对值之和取前 K，附净变化及累计量减净变化绝对值。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`revisions` (BIGINT)、`movement` (HUGEINT)、`net` (HUGEINT)、`excess_movement` (HUGEINT)
- 排序　`movement DESC,page_id`

### 窗口内有修订的页面 · [revisions/citation_transitions](revisions/citation_transitions.sql)

逐页报告窗口内显式引注由零变正、由正归零各自首次可见的时刻及未知对数，未观察到的变化时刻为空。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`first_positive` (TIMESTAMP)、`first_empty` (TIMESTAMP)、`unknown` (BIGINT)
- 排序　`page_id`

### 字节方向与引注方向组合 · [revisions/direction_matrix](revisions/direction_matrix.sql)

按父子版本字节和显式引注增量的方向组合统计修订数与不同页面数，各方向均可为未知。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`byte_direction` (TINYINT)、`ref_direction` (TINYINT)、`revisions` (BIGINT)、`affected` (BIGINT)
- 排序　`1 NULLS LAST,2 NULLS LAST`

### 有修订的自然日 · [revisions/followup_day](revisions/followup_day.sql)

按原修订日统计修订数、严格晚于原时刻且不足 24 小时再有同页修订的次数，以及未匹配且观察不足 24 小时的次数。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`edited_on` (DATE)、`revisions` (BIGINT)、`matched_again` (BIGINT)、`censored` (BIGINT)
- 排序　`edited_on`

### 已确认跨界的页面 · [revisions/length_boundary](revisions/length_boundary.sql)

按页分别统计正文长度从阈值以下进入达标范围及反向退出的次数，仅列至少一次已确认跨界的页面。

- 绑定字段　`min_bytes` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`enters` (BIGINT)、`exits` (BIGINT)
- 排序　`enters+exits DESC,page_id`

### 有合格相邻修订对的页面 · [revisions/linked_reversals](revisions/linked_reversals.sql)

对窗口内直接相连且时间递增的已核修订对，按页统计总对数、先增后减和先减后增次数，汇总反向变动中较小的绝对字节数。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`adjacent_pairs` (BIGINT)、`up_down` (BIGINT)、`down_up` (BIGINT)、`offset_bytes` (HUGEINT)
- 排序　`page_id`

### 页面的最长间隔修订对 · [revisions/longest_revision_gap](revisions/longest_revision_gap.sql)

每页取窗口内直接相连且时间递增的已核修订对中间隔最长的一对，并列取最早起点再按修订号，按间隔取前 K 页。

- 绑定字段　`k` (INTEGER)、`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`first_rev` (BIGINT)、`next_rev` (BIGINT)、`gap_seconds` (BIGINT)
- 排序　`gap_seconds DESC,page_id`

### 显式分类与链接目标名组合 · [shared_links](shared_links.sql)

对同一显式分类下链接至同一目标名的不同成员页计数，按成员页数门槛筛选后取成员页数最多的前 K 组。

- 绑定字段　`k` (INTEGER)、`min_members` (INTEGER)
- 返回列　`category` (VARCHAR)、`target` (VARCHAR)、`members` (BIGINT)
- 排序　`members DESC, category, target`

### 窗口内有修订的页面 · [versions/citation_changes](versions/citation_changes.sql)

对窗口内修订回查直接父版本，允许父版本早于窗口，按页统计显式引注增加、减少、不变、未知及可比对净变化。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`revisions` (BIGINT)、`paired` (BIGINT)、`increased` (BIGINT)、`decreased` (BIGINT)、`unchanged` (BIGINT)、`unknown_pairs` (BIGINT)、`net_marks` (HUGEINT)
- 排序　`page_id`

### 窗口内有修订的页面 · [versions/revision_changes](versions/revision_changes.sql)

对窗口内修订回查直接父版本，允许父版本早于窗口，按页统计可比与未知次数、正向增加字节及净变化，无可比对时两项字节量为空。

- 绑定字段　`start` (DATE)、`stop` (DATE)
- 返回列　`page_id` (BIGINT)、`revisions` (BIGINT)、`paired` (BIGINT)、`unknown_pairs` (BIGINT)、`added_bytes` (HUGEINT)、`net_bytes` (HUGEINT)
- 排序　`page_id`
