"""Explicit relationships and two-period audience analysis on the observation list.

Order per intent: Chinese A, Chinese B, English A, English B. The caller supplies
observation list, time bounds, snapshot semantics and the meaning of a comparable page.
"""

TEXT = {
    "relations/category_exclusive": (
        "只看至少有 {min_members} 个不同成员页的分类。按只属于这一个分类的页数选前 {k} 名，列出总成员数和独占页数。",
        "哪些分类的独占页面最多？先排除成员页不足 {min_members} 个的分类，再取前 {k} 个，附全部成员数和只归入该类的页数。",
        "Among categories with at least {min_members} distinct pages, rank the top {k} by pages belonging only to that category. Show both member counts.",
        "Which {k} categories have the most exclusive members? Require at least {min_members} distinct pages per category and show total and exclusive counts.",
    ),
    "relations/edge_reach": (
        "按目标标题把显式链接分成本页、清单内其他已核页、其他待核页和未匹配四类。每类有多少条去重链接、多少来源页和多少目标名？",
        "显式链接指向哪里？区分自链接、清单内正文已核和待核的其他页面、清单中无匹配的目标，分别统计不同来源与目标名组合数、来源页数和目标名数。",
        "Group explicit links into self-links, other checked pages, other unchecked pages and unmatched titles. Count unique source–target pairs, source pages and target names per group.",
        "Where do explicit links point? Separate self, other verified pages on the list, other unverified pages and unmatched titles. Give distinct edge, source-page and target-name counts for each group.",
    ),
    "relations/leader_link_evidence": (
        "两期访问增量前 {k} 页各链接了多少不同的目标名？列出增量及其中匹配清单内其他页面的数量，源文解析失败的计数留空。",
        "先取两期访问增量前 {k} 名，再逐页列出访问增量、去重链接目标名数和匹配到清单内其他页面的数量。无法解析时保留空值。",
        "For the top {k} pages by view gain over the two periods, show each gain, the number of distinct link targets and how many match other listed pages. Leave counts null if parsing failed.",
        "Take the {k} largest view gains across the two periods. For each page give the gain, the number of distinct link targets and the count matching other pages on the list. Keep missing source counts null.",
    ),
    "relations/reciprocal_links": (
        "清单中哪些不同页面有显式链接互相指向对方？按标题精确匹配，每对页号只列一次。",
        "请按目标标题查找双向互链的页面，排除自链接，交换顺序的同一对页号只保留一条。",
        "Which distinct listed pages link to each other by exact title? Give each pair of page IDs once.",
        "Find reciprocal explicit links between different pages on the list. Match titles exactly and count each page pair only once.",
    ),
    "relations/shared_targets": (
        "哪些链接目标的来源页涵盖的分类最多？先要求至少 {min_members} 个不同来源页，按来源分类去重总数取前 {k} 名，列出两项计数。自链接和无分类来源也计入来源页数。",
        "找出被至少 {min_members} 个页面链接的目标名，保留自链接和未归类页面。按来源页涉及的不同分类数选前 {k} 个，同时列出来源页数。",
        "Find link targets with at least {min_members} distinct source pages, including self-links and uncategorized sources. Return the top {k} by distinct source categories with both counts.",
        "Which {k} target names draw links from the widest range of categories? Require at least {min_members} source pages. Count distinct sources including self and uncategorized pages, and distinct categories.",
    ),
    "relations/topic_edit_concentration": (
        "窗口内至少有 {min_members} 个成员页被修订的分类中，修订总数前 {k} 名是哪些？同时列出全部成员数、被修订页数和单页最高修订次数。",
        "按窗口内修订总次数取前 {k} 个分类，要求每类至少 {min_members} 个不同页面有修订。附成员总数、有修订的成员数和最活跃单页的修订次数。",
        "Among categories with at least {min_members} edited pages in the window, rank the top {k} by revision count. Show total members, edited members, total revisions and the largest single-page count.",
        "Which {k} categories had the most revisions in the window? Require at least {min_members} distinct edited pages and include total and edited page counts, revisions and the maximum revisions on one page.",
    ),
    "relations/topic_visits": (
        "窗口内至少有 {min_members} 个成员页每天都有访问记录的分类中，按这些完整页的访问总量取前 {k} 名。列出总成员数、完整页数和访问量。",
        "统计各分类在窗口内逐日观测完整的成员页访问总量。只看完整页达到 {min_members} 个的分类，列出访问量最高的 {k} 类及其全部和完整成员数。",
        "Rank categories by visits from pages observed every day in the window. Require at least {min_members} complete pages and show the top {k} with total membership, complete pages and their combined views.",
        "Which {k} categories had the most views from fully observed pages in the window? Include only categories with at least {min_members} such pages. Give all-member and complete-member counts and the full-coverage visit total.",
    ),
    "relations/two_hop_gap": (
        "清单内哪些不同页面之间没有同向直链，却可以经一个中间页到达？按可选中间页数量取前 {k} 对，列出起点、终点和数量。",
        "找出可沿两条链接到达、但从起点不能直接链接到终点的有向页面对。排除起终点相同的情况，按中间页数列前 {k} 对及计数。",
        "Which {k} ordered pairs of distinct listed pages have the most two-hop routes without a direct link in that direction? Show both IDs and the count of intermediate pages.",
        "Find distinct start and end pages connected through one intermediary but lacking a direct link from start to end. Rank the top {k} ordered pairs by the number of intermediary pages and include that count.",
    ),
    "audience/fragile_categories": (
        "在至少有 {min_members} 个可比成员页的分类中，哪些两期访问净增为正，去掉增量最大的单页后却不再增长？按净增量取前 {k} 名，附可比页数、该页号和剩余增量。",
        "找出两期访问增长靠单页维持的分类，要求可比成员不少于 {min_members} 页，净增量为正但剔除头号贡献页后不大于零。按净增量列前 {k} 项及可比数、页号和余量。",
        "Among categories with at least {min_members} comparable pages, which gained views across the two periods but lost all growth without their largest contributor? Rank the top {k} by net gain and include the comparable count, gain, leading ID and remainder.",
        "Find categories with at least {min_members} comparable pages and positive net view growth that becomes zero or negative after removing the top page. List the {k} largest net gains with comparable page count, leading ID and residual change.",
    ),
    "audience/half_reach": (
        "只看两期逐日可比的页面，分别列出每期总访问量和覆盖至少一半访问量所需的最少页面数。总量为零时页数留空。",
        "两期各有多少访问量，最少几个热门页面能占到当期的一半？使用同一批完整观测页，访问总量为零时不填页数。",
        "For the same fully observed pages in both periods, report each period's total views and the fewest pages accounting for at least half. Leave the page count null for a zero total.",
        "How many top pages suffice to cover half of all views in each period? Use comparable pages only, give each total and leave the count blank if the total is zero.",
    ),
    "audience/leader_edit_lag": (
        "两期访问增量前 {k} 页的后期访问峰值最早是哪天？逐页列出增量、峰值日和从该日起到窗口内首次修订的天数，同日记零，未修订留空。",
        "看两期访问增量前 {k} 名。以各页后期首次达到最高访问量的日期为起点，算到窗口内首次修订隔了几天，含当天。保留增量、峰值日和无修订时的空值。",
        "For the top {k} by view gain, give the gain, earliest peak date in the later period and days until the first edit on or after that date within the window. Count same-day edits as zero and leave missing lags null.",
        "Take the top {k} pages by growth across the two periods. Report the gain and first day of peak views in the later period. How many days to the next edit including that day? Leave the lag blank if none occurs before the window ends.",
    ),
    "audience/leader_impact": (
        "两期按日序配对。对访问增量前 {k} 页，列出总增量、增量最大的一对日期所对应的后期日期和增量，以及去掉该对后的余量。并列取最早日。",
        "访问增量前 {k} 页的增长集中在哪天？逐页比较两期相同日序的访问差，给出总增量、最大单对增量及其最早后期日期和剩余增量。",
        "Pair days by position across the two periods. For the top {k} by view gain, show total gain, the largest paired change and its earliest later-period date, and the remaining gain.",
        "For each of the {k} largest view gains, compare corresponding days in the two periods. Give the full change, the maximum daily difference, its first date in the later period and the change excluding that pair.",
    ),
    "audience/leader_peers": (
        "两期访问增量前 {k} 页各有多少其他页面与其同属至少一个分类？列出增量、去重同类页数、其中可比页数和访问正增长页数。榜中页源文无法解析时三项计数留空。",
        "按两期访问增量取前 {k} 页，逐页给出增量及共享分类的其他页面总数、可比数和增长数。跨分类去重，榜中页无法解析时计数留空。",
        "For each of the top {k} by view gain, count other pages sharing any category, comparable peers and peers with rising views. Show the gain, deduplicate peers and leave counts null if the ranked page cannot be parsed.",
        "Take the top {k} pages by view gain over two periods. Include each gain and distinct counts of other pages sharing categories, those comparable and those growing. Use null counts for unparsed leaders.",
    ),
    "audience/leader_sensitivity": (
        "两期按日序一一配对，每次剔除一对日期的访问差，在全部可比页面中重排访问增量前 {k} 名。按后期日期列出新榜页数和留在榜上的原榜页数。",
        "两期访问增量前 {k} 名对单日变化有多敏感？每次扣除一对同序日的差额，从全部可比页重排，给出对应的后期日期、新榜长度和与原榜重合的页数。",
        "Pair the two periods by day position. Omit one pair at a time and rerank all comparable pages by view gain for the top {k}. For each later date report list size and overlap with the original ranking.",
        "How stable is the top {k} by view gain? Remove each corresponding day pair in turn, rerank the full comparable set and give the later date, new list size and count retained from the original list.",
    ),
    "audience/leader_sources": (
        "对两期访问增量前 {k} 页，列出增量、有链接指向该页的其他去重页数、其中可比页数及可比来源页后期访问总量。没有可比来源时总量留空。",
        "哪些两期访问增量前 {k} 页有其他页面指向它们？保留完整榜，逐页给出增量、不同来源页数和可比来源页数，再合计可比来源页后期访问量，没有可比来源时留空。",
        "For the top {k} by view gain, include gain, distinct other pages linking in, comparable sources and their combined later-period views. Leave that total null if there are no comparable sources.",
        "Keep all {k} leaders by view gain across the periods. Show each gain and count distinct other linking pages and comparable linking pages. Sum later views for comparable sources only, using null when none qualify.",
    ),
    "audience/share_gains": (
        "在两期可比页面中，访问份额上升最多的 {k} 页是哪些？给出访问量增量和份额差的分子、公分母。任一期总量为零时不排名。",
        "只看两期访问占比提高的页面，按占比增幅取前 {k} 名，附实际访问量增量和份额增量的精确分子与公分母。某期总访问量为零就不出榜。",
        "Among comparable pages with rising shares of views, list the top {k} by share gain. Include the change in views and the numerator and common denominator of the share change. Skip ranking if either period totals zero.",
        "Which {k} pages made the largest positive gains in share of all comparable views? Give the signed change in view count and the share increase as an exact fraction. Return no ranking if either period has zero total views.",
    ),
}
