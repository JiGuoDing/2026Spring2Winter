"""Alternative user phrasings for revision comparisons and rolling analytics.

The caller supplies the page scope, as-of time and explicit window bounds.
"""
TEXT = {
    'versions/citation_changes': (
        '对窗口内的每次修订，和直接父版本比较显式引注数，父版本可以早于窗口。逐页列出修订总数、可比和未知次数、增加、减少和不变的次数，以及可比部分的净增量。没有可比记录时净增量留空。',
        '各页在窗口内改了几次？请往前查到每次修订的父版本，必要时查到窗口之前。统计能比较和无法比较的次数，再把可比的显式引注变化分成增、减、持平，给出净变化，没有可比项就留空。',
        'Compare each revision in the window with its direct parent, even if the parent predates the window. For each page, report total, comparable and unknown counts, increases, decreases and ties in explicit citation counts, and the net change over known pairs. Leave the net blank if none are comparable.',
        'How did explicit citation counts change on each edited page? Look up the parent of every in-window revision, going back before the window if needed. Give total edits, known and unknown comparisons, counts up, down and unchanged, and net change from known pairs only. Leave it blank if there are none.',
    ),
    'versions/revision_changes': (
        '逐页核对窗口内各次修订和直接父版本的字节差，父版本可在窗口之前。列出总次数、可比次数和未知次数，再给出可比修订的正增量之和与净变化。没有可比项时两项字节数都留空。',
        '窗口内每页修订了几次，几次能查清相对父版本的字节变化，几次查不清？父版本允许早于窗口。对可比记录分别累计新增字节和有增有减的净字节数，无可比记录则两项均留空。',
        'For each page, compare in-window edits to their direct parents, including parents before the window. Report total, known and unknown comparisons, the sum of positive byte changes and the signed net change. Leave both sums blank if no pair is comparable.',
        'How many revisions did each page have in the window, and how many byte differences are known or unknown? Include earlier parents when needed. Sum just the gains and then all signed differences over comparable pairs. Return two blanks if there are no such pairs.',
    ),
    'revisions/direction_matrix': (
        '把窗口内每次修订相对父版本的字节数和显式引注数变化分别分成增加、减少、不变、未知。每种组合各有几次修订、涉及多少个不同页面？',
        '请交叉统计窗口内正文长度和显式引注数的变化方向。两项都与父版本比较，分别保留增、减、持平和无法判断，按组合给出修订次数和去重页数。',
        'For each revision in the window, compare bytes and explicit citation counts with the parent. Label each change up, down, unchanged or unknown. How many revisions and distinct pages fall into each combination?',
        'Cross-tabulate the directions of byte and explicit citation changes from parent to child for edits in the window. Keep unknowns separate from increases, decreases and ties on either axis. Report edits and unique pages per cell.',
    ),
    'revisions/citation_transitions': (
        '对窗口内有修订的每页，找出相对父版本显式引注数首次从零变正和首次从正归零的时间。没看到的方向留空，并列出无法比较的修订次数。',
        '逐页看窗口内的修订，哪一刻第一次从没有显式引注变为有引注，又在哪一刻第一次从有变无？两种变化分别与父版本比较，未出现就留空，另报未知次数。',
        'For every edited page, when in the window did explicit citations first go from zero to positive and first from positive to zero relative to the parent? Leave unobserved times blank and count unknown comparisons.',
        'Check each in-window revision against its parent. Per page, give the earliest gain from zero and the earliest drop to zero in explicit citation counts, independently. Keep missing times blank and report how many pairs could not be compared.',
    ),
    'revisions/length_boundary': (
        '窗口内哪些页面的正文长度跨过了 {min_bytes} 字节这条线？与父版本相比，分别统计从不足变成达标和从达标跌到不足的次数，等于门槛算达标。只列确认跨过的页面，按总次数从多到少排。',
        '以至少 {min_bytes} 字节为达标，逐页统计窗口内修订相对父版本达标和失去达标状态各多少次。只保留至少一次确认跨界的页面，跨界最多的排在前面。',
        'Which pages crossed the {min_bytes}-byte threshold in the window? Count moves from below to at least the threshold and the reverse against each parent. Include only confirmed crossings and rank pages by total crossings, highest first.',
        'Treat a page as meeting the size target at {min_bytes} bytes or more. For each page with a verified crossing in the window, count entries and exits relative to the parent and sort by the combined count in descending order.',
    ),
    'revisions/followup_day': (
        '按窗口内原修订日期统计每天的修订总数，以及同页在之后不足 24 小时内又有修订的次数。同一时刻的不算后续。到窗口结束还没看到后续且观察不足 24 小时的，另报次数。',
        '请逐日汇总窗口内的修订。每次修订后，同页是否在严格晚于它且未满 24 小时时又被编辑？按原修订日给出总次数、匹配次数和未匹配且窗口剩余不足 24 小时的次数。',
        'Group edits by their original day in the window. Count all revisions and those with a strictly later edit to the same page less than 24 hours later. Separately count unmatched edits with fewer than 24 hours left to observe.',
        'For each revision day, how many edits were there, how many were followed on the same page within the open interval of zero to 24 hours, and how many had no match before the window cut their observation short of 24 hours?',
    ),
    'revisions/linked_reversals': (
        '只看窗口内同页直接相连、时间严格递增、各自都核对过父版本的两次修订。每页有多少对，字节变化先增后减和先减后增各几对？对每次反向变化取两次变动绝对值中较小的一个，再按页求和。',
        '在窗口内找出两次修订都已核对父版本、后一次直接接续前一次且时间更晚的修订对。按页统计总对数和两种字节增减反转的次数，并把每次反转中较小的变动幅度加起来。',
        'Consider same-page edits in the window where the later revision is a direct child of the earlier one, times strictly increase and both parent comparisons are verified. Per page, count all pairs, gains followed by losses and losses followed by gains. Sum the smaller absolute byte change in each reversal.',
        'For each page, take verified byte changes on two directly linked revisions strictly increasing in time, both in the window. How many pairs are there, how often do gains turn to losses or losses to gains, and what is the sum of the smaller magnitudes across those reversals?',
    ),
    'revisions/longest_revision_gap': (
        '在窗口内找同页直接相连、时间严格递增且两次都核实过父版本的修订对。每页取间隔最长的一对，并列选起点最早、再按两次修订号从小到大选。列出间隔最长的前 {k} 页、两次修订号和相隔秒数。',
        '哪些页面的直接父子修订相隔最久？两次修订都须在窗口内，时间先后分明，且各自的父版本都已核实。每页只留最长间隔，同长按起始时间和两次修订号取最早最小者。给我前 {k} 页的修订号和秒数。',
        'Find the longest gap per page between directly linked revisions in the window. Require strictly increasing times and two verified parent comparisons. Break ties by earliest start and then by the two revision IDs ascending. Show both IDs and the gap in seconds for the top {k} pages.',
        'Which {k} pages have the longest waits between a revision and its strictly later direct child? Both edits must fall in the window and have verified parents. Give each page’s longest gap in seconds and both revision IDs, preferring the earliest start and then the lowest IDs on ties.',
    ),
    'revisions/byte_turnover': (
        '取窗口内至少修订两次、每次相对父版本的字节变化都能确定的页面。按变化绝对值之和取前 {k} 页，列出修订次数、累计变动、净变化和累计变动减去净变化绝对值的差额。',
        '窗口内哪些页面累计改动的字节数最多？只看至少两次修订且字节差都已知的页。将每次变化取绝对值后累计，列出累计量最大的前 {k} 页，附次数、净增减及累计量超出净变化绝对值的部分。',
        'Rank pages with at least two edits in the window and a known byte change from the parent for every edit. For the top {k} by sum of absolute changes, give edit count, that sum, net change and the sum minus the absolute net change.',
        'Which {k} pages saw the most total byte movement in the window? Require two or more edits and no missing byte differences. Report revision counts, total movement in either direction, signed net change and how much movement exceeds the magnitude of that net change.',
    ),
    'revisions/attention_on_change': (
        '窗口内至少修订两次且每次字节差都已知的页面中，按变化绝对值之和取前 {k} 页。逐页找单次变化幅度最大的修订，并列取最早、再取最小修订号。按榜单顺序给出修订号、日期、带正负号的字节变化和当日访问量，缺测留空。',
        '先按窗口内各次字节变化的绝对值总和排出前 {k} 页，要求每页至少两次修订且变化都可核。照此顺序列出各页变动最大的一次修订的编号、日期、字节增减和当天访问量。幅度相同取时间最早、编号最小的，访问缺项不要补零。',
        'Take the top {k} pages by total absolute byte change in the window, requiring at least two edits and all changes known. In rank order, show each page’s largest absolute change, with revision ID, date, signed byte change and visits that day. Prefer the earliest time then lowest ID on ties. Leave missing visits blank.',
        'For pages with at least two edits and complete byte differences in the window, rank by the sum of change magnitudes. For the first {k}, keep that order and report the biggest single change by magnitude, its revision ID, day, signed size and daily visits. Break ties by time then ID ascending and retain missing traffic as unknown.',
    ),
    'rolling/attention_by_refs': (
        '只看窗口内每天都有访问记录的页面。按请求到达时的显式引注数分成未知、零、正数但低于门槛、达到或超过门槛四档，门槛取 {threshold} 次，统计各档页数和窗口访问总量。',
        '窗口内逐日访问记录齐全的页面，按请求到达时的显式引注数分组后各有多少页、多少访问量？未知和零各列一档，正数再按是否达到 {threshold} 次分为两档。',
        'For pages with visits recorded every day in the window, group by explicit citation count at request arrival. Show page counts and total visits for unknown, zero, positive below the cutoff, and at or above it. Use {threshold} as the cutoff.',
        'How many pages and visits fall in each citation band? Require complete daily traffic in the window. Separate unknown and zero explicit citation counts at request arrival, then split positive counts at {threshold}, including equality in the upper band.',
    ),
    'rolling/coverage_flow': (
        '每页在前后两期分别有几天记录了访问量？按这两个天数的组合统计页数，两期都没有观测的页面也算进去。',
        '帮我做一张两期访问记录覆盖表。按每页前期、后期各有记录的天数交叉分组，列出每组页数，别漏掉两期都是零天的页面。',
        'For each page, count days with traffic records in each of the two periods. How many pages have each combination of day counts? Include pages with no records in either period.',
        'Cross-tabulate pages by the number of observed traffic days in the earlier and later periods. Keep the zero-day, zero-day group as well.',
    ),
    'rolling/edit_clusters': (
        '同一页上相邻修订间隔不超过一小时就归到同一段。窗口内至少有两次修订的时段中，按次数取前 {k} 段，列出页号、起止时间和次数。同页可以多次上榜。',
        '窗口内哪些时段的修订最密集？逐页按时间排列，间隔超过一小时才另起一段。去掉只有一次修订的段，按修订数列前 {k} 段的页号、首末时间和次数，不限制每页的入榜段数。',
        'Within each page, group edits in the window while successive gaps are at most an hour. Keep groups of at least two edits. Show the top {k} groups by edit count with page ID, first and last times and count. A page may appear more than once.',
        'Which {k} editing stretches had the most revisions in the window? Start a new stretch on a page only after a gap over one hour. Exclude single edits, allow multiple stretches per page and list the page, start, end and count.',
    ),
    'rolling/edit_neighbors': (
        '逐页找窗口内首次修订的日期，比较前一个和后一个自然日的访问量。列出日期、两天的访问量和后减前的差值。越出窗口或缺测的值留空，任一侧缺失时差值也留空。',
        '每个有修订的页面，窗口内第一次编辑发生在哪天？把紧邻的前一天、后一天访问量和两者的增减列在一起。只用窗口内的记录，缺哪天就空哪天，凑不齐两天就不算差值。',
        'For each page edited in the window, give the first edit date, visits on the preceding and following calendar days, and the latter minus the former. Leave missing or out-of-window values blank, including the difference if either side is unavailable.',
        'How did visits differ on the two days immediately around each page’s first edit day in the window? Show the edit date, both daily counts and the after-minus-before difference. Keep unavailable days blank and only compute a difference when both counts are in the window and known.',
    ),
    'rolling/growth_streak': (
        '窗口内每页访问量严格逐日上升的最长一段有几天？首日也算，至少两天，缺日、持平或下降就中断。并列取最早一段，按天数列出前 {k} 页、起始日期和持续天数。',
        '找出连续增长时间最长的前 {k} 页。窗口内访问量要连续按自然日严格增加，至少覆盖两天，天数含第一天，少一天记录就重新算。每页只报最长段的起始日和天数，同长取较早的。',
        'Rank the top {k} pages by longest run of strictly increasing daily visits in the window. Count the first day and require at least two days. Missing dates, ties and drops break a run. Show start date and length, choosing the earliest run on ties per page.',
        'Which {k} pages sustained growth in visits for the most consecutive calendar days in the window? Require a strict rise each day without gaps and at least two days including the first. Give each page’s earliest longest run, with its start and day count.',
    ),
    'rolling/paired_rises': (
        '把等长的两期按日序逐一配对，找每天都有记录且后期每天都高于前期对应日的页面。按最小单日增量、总增量依次从大到小取前 {k} 页，列出这两个增量。',
        '哪些页面两期逐日对比时每一对访问量都上升？两期等长，缺一天就不参加。先比各页最小的一次日增量，再比总增量，都是越大越靠前。给出前 {k} 页和这两项数值。',
        'Match days by position across two equal periods. Keep pages with all days observed and higher visits in every later-day pair. Rank by minimum daily gain then total gain, both descending, and show both values for the top {k} pages.',
        'Which pages gained visits on every corresponding day of the later period? Compare equal periods and require all daily pairs. Give the top {k} by largest minimum daily gain, breaking ties by greater total gain, and report both gains.',
    ),
    'rolling/peak_overlap': (
        '对窗口内每天都有访问记录的页面，逐页统计访问量达到该页最高值的天数，以及其中有修订的天数。并列峰值日全部计入，同一天改多次只算一天。',
        '窗口内每页有几天达到访问峰值，这些日子里有几天也发生过编辑？只查逐日观测完整的页面，峰值相同的日期都保留，编辑按天去重。',
        'For pages with daily traffic recorded throughout the window, count dates tied for each page’s peak visits and how many of those dates had an edit. Count each edited date only once.',
        'How many days did each fully observed page reach its highest daily visits in the window, and on how many of those days was it revised? Include all tied peaks and ignore repeat edits within a day.',
    ),
    'rolling/rank_turnover': (
        '两期都每天有访问记录的页面中，哪些进入或退出了访问总量前 {k} 名？两期分别按总访问量排名，同量时页号小的排前面。只列进出榜的页号和前后名次。',
        '用同一组两期逐日观测完整的页面，分别排出前期和后期的访问总量榜，平手按页号升序。请给出仅在其中一期排进前 {k} 名的页面及两次排名。',
        'Among pages observed every day in both periods, which entered or left the top {k} by total visits? Rank each period separately, breaking ties by lower page ID. Show only those pages with both ranks.',
        'Use the same fully observed pages for both periods and rank by each period’s visit total, lower page IDs first on ties. List page IDs and both positions for pages in the top {k} in exactly one period.',
    ),
}
