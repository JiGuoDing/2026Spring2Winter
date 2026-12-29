"""Question bodies for page, editing, observation and source analyses."""

TEXT = {
    "category_counts": (
        "哪些显式分类收录的页面最多？按不同成员页数列出前 {k} 个分类及页数。",
        "每页在同一显式分类里只算一次。请按成员页数给我排前 {k} 的分类和计数。",
        "Which {k} explicit categories have the most distinct member pages? Show their counts.",
        "Count each page once per explicit category. Give me the top {k} categories and their membership counts.",
    ),
    "edit_days": (
        "每天有多少页发生修订，共修订多少次？没有修订的日期也要列出，填零。",
        "按日列出修订涉及的去重页数和修订总次数，保留两项都为零的日子。",
        "How many distinct pages were edited each day, and how many edits were there? Include days with zero edits.",
        "Give me a daily series of edited page counts and total revisions. Keep dates when both counts were zero.",
    ),
    "prefix_roots": (
        "期初标题以「{prefix}」开头的页面有哪些父修订号为零的修订？区分大小写，按时间列出页号、修订号和时刻。",
        "区分大小写匹配期初标题前缀「{prefix}」。只列父修订号为零的记录，按先后给出页号、修订号和时间。",
        "For opening-list titles starting with “{prefix}” exactly, list revisions with parent ID zero in time order. Give page ID, revision ID and time.",
        "Match the case-sensitive prefix “{prefix}” on titles in the opening list. Show page IDs, revision IDs and timestamps in chronological order where the parent revision ID is zero.",
    ),
    "repeat_edits": (
        "哪些页面至少有 {min_days} 个不同日期发生过修订？按活跃天数再按修订总次数降序列出两项。",
        "逐页统计修订天数和总次数，只列活跃满 {min_days} 天的页面。先看天数多的，再看次数多的。",
        "Which pages saw edits on at least {min_days} distinct days? Show active days and total edits, highest first in that order.",
        "List pages edited on {min_days} or more days. Report and sort by days active, then total revisions, both descending.",
    ),
    "repeat_leaders": (
        "按每天有记录页面的访问量取前 {k} 名。哪些页上榜至少 {min_days} 天？给出上榜天数和最高名次。",
        "只看当日有记录的页面，列出至少 {min_days} 天进入日访问量前 {k} 的页面及上榜天数、最佳排名。",
        "Take the top {k} by views each day among pages observed that day. Which pages made it on at least {min_days} days? Give their day counts and best ranks.",
        "Which pages spent {min_days} or more days in the daily top {k} by views? Rank only pages with records that day. Show days listed and best position.",
    ),
    "shared_links": (
        "同一显式分类下，至少 {min_members} 个不同成员页共同链接到哪些目标名？按来源页数取前 {k} 个分类和目标名组合，附页数。",
        "按显式分类和链接目标名分组，每页在每组只计一次。至少有 {min_members} 个来源页的组中，页数最多的 {k} 组各有多少页？",
        "Which explicit category and link target pairs have the most distinct member pages linking to that name? Require at least {min_members} pages and show the top {k} pairs with counts.",
        "Within each explicit category, count distinct pages linking to each target name. Keep counts of at least {min_members} and list the {k} largest category and target combinations.",
    ),
    "extended/byte_changes": (
        "只与窗口内同页的直接父版本比较。逐页列出可比和缺项次数、正向增加字节之和与净变化，没有可比记录时两项字节数留空。",
        "按页汇总修订前后的字节增减，只用窗口内的同页直接父修订。给出可比数、不可比数、只计增长的总量和净增量，无法比较的页保留空值。",
        "Compare edits only with direct parents on the same page inside the window. Per page, count comparable and missing changes and sum positive and net byte changes. Leave both sums blank if none are comparable.",
        "Using only same-page parent revisions in the window, show each edited page’s comparable and unknown counts, total bytes added ignoring decreases, and net change. Keep both totals null when no comparison is possible.",
    ),
    "extended/category_overlap": (
        "哪些显式分类之间至少有 {min_members} 个共同成员页？每对只算一次，按共同页数列出前 {k} 对和数量。",
        "按共享的不同页面数给显式分类对排名，不区分先后。只看重合至少 {min_members} 页的前 {k} 对，附重合页数。",
        "Which pairs of explicit categories share at least {min_members} distinct pages? List each pair once and show the top {k} by shared page count with counts.",
        "Rank unordered pairs of explicit categories by their overlap in pages. Give me the {k} largest overlaps of at least {min_members} pages and their sizes.",
    ),
    "extended/category_uncited": (
        "至少有 {min_members} 个成员页的显式分类中，哪些分类的零引注页最多？给出前 {k} 个分类的成员页数、零引注页数和引注未知页数。",
        "只考虑成员达到 {min_members} 页的显式分类。按确认没有显式引注的页数排前 {k} 名，同分先列成员多的，另报总页数和引注未知页数。",
        "Among explicit categories with at least {min_members} pages, which {k} have the most pages with zero explicit citations? Show total members, confirmed zero counts and unknown counts.",
        "Require at least {min_members} distinct members per explicit category. Rank the top {k} by pages with zero explicit citations, breaking ties by larger membership. Give that count, total members and pages of unknown citation status.",
    ),
    "extended/daily_coverage": (
        "每天按访问记录的匹配状态统计页数，分别合计同号同名和同名缺号的访问量。某项全都未知时留空。",
        "逐日列出各种访问匹配状态涉及的页面数、页号标题均匹配的访问总量，以及同标题缺页号的总量。没有已知值的项留空。",
        "For each day and view match status, count pages and total views separately for exact ID and title matches and same-title records without IDs. Leave a total blank when all its values are unknown.",
        "Break down daily page counts by view matching status. Show separate view totals for matching titles with matching IDs and with no IDs, leaving wholly unknown totals null.",
    ),
    "extended/edited_missing": (
        "只看当天有修订的页面，按当日访问记录匹配状态分别统计页日数和不同页数，同页同日去重。",
        "修订当天的访问记录匹配情况如何？按状态给出不同页面与日期的组合数，再给去重页数。",
        "For pages edited that day, group by view match status and count distinct page-day pairs and distinct pages.",
        "How well did view records match on days with edits? For each status, count each edited page once per day and also count unique pages across days.",
    ),
    "extended/first_seen": (
        "窗口内最早出现修订的 {k} 个页面是哪些？按首次修订时间列出页号、该时刻和窗口内总修订次数。",
        "把各页在窗口内第一次匹配到的修订按时间排序，取最早的 {k} 页，附首次匹配时刻和期间修订数。",
        "Which {k} pages had the earliest first edits within the window? Give page IDs, first edit times and total edits in the window.",
        "Sort pages by their first observed revision in this period. Show the earliest {k} with timestamps and full-period revision counts.",
    ),
    "extended/leader_edits": (
        "取两期每天都有访问记录的页面，按访问增量列出前 {k} 页的增量和前后两期各自的修订次数，没有修订记零。",
        "访问增量前 {k} 页在两期分别修订多少次？只让逐日观测完整页参与排名，保留零修订的页并附增量。",
        "Take the top {k} by view gain among pages observed daily in both periods. Show each gain and edit counts for each period, including zeros.",
        "How often was each of the top {k} pages by view change edited in each period? Rank only pages with complete daily observations and keep both the view change and zero edit counts.",
    ),
    "extended/link_prefix": (
        "链接目标名以「{prefix}」开头的显式链接出现了多少次？区分大小写，另算不同来源页、目标名和来源页与目标名组合的数量。",
        "区分大小写筛选目标名前缀「{prefix}」，统计链接总次数、去重来源页数、去重目标名数和去重边数。没有匹配就都填零。",
        "How often do explicit links target names starting with “{prefix}” in this exact case? Count occurrences, distinct source pages, target names and source-target pairs.",
        "Use the case-sensitive prefix “{prefix}” on link target names. Count all links, unique source pages, distinct target names and distinct edges. Return four zeros if none match.",
    ),
    "extended/peak_day": (
        "逐日观测完整的页面中，单日访问峰值最高的 {k} 页有哪些？给出峰值、最早达到该值的日期和观测天数。",
        "按单日最高访问量给每天都有记录的页面排名。列出前 {k} 页的峰值日、访问量和记录天数，并列峰值取最早日。",
        "Among pages with observations every day, which {k} had the highest single-day peak views? Show each peak, its earliest date and the number of days observed.",
        "Rank pages with complete daily data by their busiest day. Give the top {k} with peak date, view count and days observed. Use the earliest date for tied peaks.",
    ),
    "extended/ref_per_size": (
        "按源文是否达到 {min_bytes} 字节分组。各组共多少页，多少页的显式引注数已知？只对已知页合计引注数和字节数。",
        "把源文短于 {min_bytes} 字节的页面和其余页面分开，列出每组总页数、引注已知页数，以及这些已知页的显式引注和字节总量。",
        "Group pages below and at or above {min_bytes} source bytes. Count all pages and those with known explicit citation counts. Sum citations and bytes only for the latter.",
        "Split pages by whether their source reaches {min_bytes} bytes. Report group sizes, pages with known explicit citations and the totals of citations and bytes across those known pages.",
    ),
    "extended/singleton_categories": (
        "哪些显式分类只有一个不同的成员页？按分类名升序列出前 {k} 个和各自唯一的页号。",
        "找出成员去重后只剩一页的显式分类，按名称从小到大取 {k} 个，附对应页号。",
        "Which explicit categories contain only one distinct page? List the first {k} by category name in ascending order with each page ID.",
        "Find explicit categories with exactly one member after deduplicating pages. Sort by name and show the first {k} and their sole page IDs.",
    ),
    "extended/unmatched_runs": (
        "哪些页面连续至少 {min_days} 天没有同号同名的访问记录？按持续天数列出最长的 {k} 段，附页号、起日和天数。",
        "找出页号和标题均匹配的访问记录连续缺失满 {min_days} 天的时段，保留同页多段。给出最长 {k} 段的页号、开始日期和长度。",
        "Which pages went at least {min_days} consecutive days without view records matching both ID and title? Show the {k} longest gaps with page ID, start date and duration.",
        "List the {k} longest runs of missing exact ID and title matches in view data, at least {min_days} days each. Give page, starting day and length, allowing multiple runs per page.",
    ),
}
