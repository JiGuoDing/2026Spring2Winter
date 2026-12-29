"""Two requested tables per question. Both measurements use the same population."""

BRIEFS = {
    "traffic_brief": ["growth_top", "rolling/rank_turnover"],
    "outreach_brief": ["growth_top", "audience/half_reach"],
    "editing_brief": ["edit_days", "repeat_edits"],
    "coverage_brief": ["extended/daily_coverage", "extended/unmatched_runs"],
    "topics_brief": ["category_counts", "extended/singleton_categories"],
}

TEXT = {
    "traffic_brief": (
        "增长榜上哪些页面新进了热门榜？请给两张表。只看相邻两期每天都有访问记录的页面，每期 {width_days} 天。第一张按后期减前期列出访问增量前 {k} 页、两期总量和差额。第二张按各期总访问量分别排名，列出进入或退出前 {k} 的所有页面及两次名次。同分按页号升序。再按增长榜顺序列出其中前期未入榜、后期新进总访问量前 {k} 的页号。",
        "用两张表对照访问量的增长和热门页面的更替。两期各 {width_days} 天，只用逐日记录齐全的同一批页面。一张表列访问增量最大的 {k} 页及两期访问量和增量，另一张列只有一期进入总访问量前 {k} 的所有页面和两次排名。同分时页号小的优先。请从增长榜中找出后期才进入总访问量前 {k} 的页面，按增长榜原顺序给出页号。",
        "Which growth leaders newly entered the most viewed list? Give two tables for pages observed daily across consecutive {width_days}-day periods. Show the top {k} by later minus earlier views with both totals and the change. Separately list all pages entering or leaving the top {k} by period views, with both ranks. Break ties by lower page ID. In growth order, also list the growth leaders’ IDs that reached the top {k} by total views only in the later period.",
        "Give me two tables for consecutive {width_days}-day periods using the same pages with complete daily observations. Show the {k} largest view changes with both totals and the difference. To track turnover, show both ranks for every page in the top {k} by total views in exactly one period. Use ascending page ID for ties. Then list the IDs on the growth table that newly entered the later period’s top {k} by total views, preserving growth order.",
    ),
    "outreach_brief": (
        "哪些页面带来最多新增访问，整体流量又有多集中？只用相邻两期每天都有记录的页面，每期 {width_days} 天。一张表列访问增量前 {k} 页、两期访问量和差额。另一张按期列总访问量和覆盖至少一半访问量所需的最少页数，按全部可比页算，总量为零时页数留空。",
        "用两张表看访问增长和流量集中度。对比相邻两个 {width_days} 天的时段，只看逐日观测完整的页面。先列后期减前期访问量最大的 {k} 页及两期总量和增量。再从全部可比页统计各期总访问量及最少几页能占到一半，总量为零则页数留空。",
        "Where did views grow most, and how concentrated was traffic? Use pages observed daily across two consecutive {width_days}-day periods. Show the top {k} by view gain with both totals and the difference. In a second table use all comparable pages to show each period’s total views and the fewest pages covering at least half. Leave the count blank for zero total views.",
        "Compare growth and concentration over two consecutive {width_days}-day periods using the same fully observed pages. First list the {k} largest changes in views with both totals and the later minus earlier difference. Then show total views and the minimum page count reaching half for each period across the entire comparable set. Leave that count null when the total is zero.",
    ),
    "editing_brief": (
        "我想看修订集中在哪几天，哪些页面被持续编辑。逐日列出修订的不同页数和总次数，无修订日填零。另列至少有 {min_days} 个不同日期发生修订的页面、活跃天数和修订总次数。",
        "请给我修订日报和反复编辑的页面清单。日报按天统计去重页数和修订次数，保留零值日。清单只收录至少 {min_days} 天有修订的页面，按活跃天数、修订次数依次降序列出两项。",
        "Which days were busiest, and which pages kept getting edited? Give daily counts of distinct edited pages and revisions, including zeros on quiet days. Separately list pages edited on at least {min_days} distinct days, with active days and total edits.",
        "Give me two tables on editing activity. Count unique edited pages and total edits per day, retaining days with no edits. Then list pages edited on {min_days} or more days, reporting active days and edit counts in descending order of those two measures.",
    ),
    "coverage_brief": (
        "我想先看每天的访问记录覆盖，再排查持续缺测的页面。按日和匹配状态给出页数、同号同名访问总量和同名缺号总量，某项全未知时留空。另列连续至少 {min_days} 天缺同号同名记录的最长 {k} 段，附页号、起日和天数，同页可多段。",
        "帮我做访问数据核查。第一张表按日期和匹配状态列页数，分别合计同号同名和同名缺号的访问量，没有已知值的项留空。第二张表逐页找同号同名记录连续缺失满 {min_days} 天的区间，按时长列前 {k} 段的页号、起日和长度。",
        "How complete were daily view records, and where did gaps persist? By day and match status, give page counts and separate view totals for matching titles with matching IDs and with no IDs. Keep wholly unknown sums null. Separately list the {k} longest runs missing an exact match for at least {min_days} days, with page, start and length. Allow multiple runs per page.",
        "Give me a daily coverage table and a gap list. For each date and match status show page count and two view totals, exact matches and same-title records without IDs. Leave a total blank if all values are unknown. List the longest {k} gaps without exact matches lasting {min_days} days or more, showing page ID, start date and duration.",
    ),
    "topics_brief": (
        "我想对照成员最多的分类和只涉及一页的分类。每页在同一分类内只算一次。一张表列成员页数最多的 {k} 个分类和页数，另一张按分类名升序列出前 {k} 个只有一个成员页的分类和唯一的页号。",
        "哪些分类覆盖面广，哪些分类只有一页？按去重成员页数列出前 {k} 个分类及页数，再单列只有一个不同成员页的分类，按名称升序取前 {k} 个并附页号。",
        "Which categories have broad coverage and which have just one page? Count each page once per category. Show the top {k} categories by membership with their counts. Separately show the first {k} single-page categories by name in ascending order, with each sole page ID.",
        "Give me two category tables. Rank the {k} largest categories by distinct page count and include those counts. To review narrow topics, list the first {k} categories with exactly one distinct member in ascending name order and show the member page IDs.",
    ),
}
