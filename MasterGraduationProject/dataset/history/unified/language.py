"""Bilingual, controlled questions for the frozen February observation lists.

The reverse lookup checks the closed vocabulary and typed slots, not free text
understanding. No question is selected using an answer or a cache event.
"""
from itertools import product


DEFAULTS = {
    "zh": (
        "按请求到达时的权限与可见版本查询。页面限英文维基期初观察清单的 12,596 页。"
        "日访问量从统计日 UTC 零时起满 48 小时可读，连续两期截至最近可读日，"
        "只比较两期每天均有同号同名记录的页面。访问增量为后期总量减前期总量，修订次数取后期。"
        "引注按当前源文显式 ref 起始标记计次，未知单列，不推断参考资料是否充分。"
        "页面排名同分按页号升序。年报限观察清单的 20 家公司，以接收后下一个 UTC 零时为可读时刻。"
        "最新按期末日判断，待查更正暂停使用相关金额。美元金额缺失留空，营运资本为流动资产减流动负债，"
        "仅两项均已知时参与排名，同分按公司编号升序。所有榜单最多返回指定条数。"
    ),
    "en": (
        "Use the caller's access rights and the versions visible at arrival. Use the opening list of "
        "12,596 English Wikipedia pages. Each UTC day's views become available 48 hours after the day starts. "
        "Compare consecutive periods ending on the latest available day. Require matching page ID and title "
        "every day. Growth is the later total minus the earlier total. Count edits in the later period. "
        "Count explicit opening ref tags in the current source, keeping unknown counts separate. "
        "Break ties by ascending page ID. For the 20 tracked companies, annual filings become available "
        "at the next UTC midnight after receipt. Latest means latest period end. Withhold amounts pending "
        "amendment review. Leave missing USD amounts null. Rank by current assets minus current liabilities "
        "when both are known, breaking ties by ascending CIK. Return at most the requested number of rows."
    ),
}

# Two distinct wordings in each language. Closed fields make the date,
# comparison direction and filtering order explicit in the actual request.
_TEXT = {
    "growth_top": (
        "比较最近两期，每期 {width_days} 天。访问增量前 {k} 页有哪些？给出两期访问量和差额。",
        "把相邻两个 {width_days} 天的访问量作对比，列出增量最大的 {k} 个页面，附前后两期的数字和增量。",
        "Which {k} pages gained the most views over the last two {width_days}-day periods? Show both totals and the change.",
        "Compare views in consecutive {width_days}-day periods. Give me the top {k} pages by change, with both totals and the difference.",
    ),
    "rank_then_check": (
        "按两期各 {width_days} 天的访问增量先取前 {k} 页。逐页标出后期修订至少 {min_edits} 次且当前显式引注为零的情况，保留整榜。",
        "我要完整的访问增量前 {k} 名，每期 {width_days} 天。列出后期修订次数和当前显式引注数，标明哪些页修订满 {min_edits} 次且没有显式引注。",
        "Take the top {k} pages by view gain over two {width_days}-day periods. Keep every row and flag pages with at least {edit_count} in the later period and no explicit citations now.",
        "Show the full top {k} by view gain for two {width_days}-day periods. For each page, check for zero explicit citations now and at least {edit_count} in the later period.",
    ),
    "check_then_rank": (
        "比较两期各 {width_days} 天的访问量。先筛出后期修订至少 {min_edits} 次且当前显式引注为零的页面，再按访问增量取前 {k} 页。",
        "哪些页面在后一期修订满 {min_edits} 次而当前没有显式引注？只在这些页面中按访问增量排前 {k} 名，每期 {width_days} 天。",
        "For two {width_days}-day periods, first require at least {edit_count} in the later period and zero explicit citations now. Rank the qualifying pages by view gain and return the top {k}.",
        "Among pages with no explicit citations now and at least {edit_count} in the later period, which {k} gained the most views? Use two {width_days}-day periods.",
    ),
    "screen_comparison": (
        "每期 {width_days} 天，要求后期修订至少 {min_edits} 次且当前显式引注为零。给出访问增量前 {k} 页的逐页核查表和先筛选再排名的前 {k} 页，标出后一个榜新增的页号。",
        "先筛选会让哪些页新进访问增量前 {k} 名？比较两期各 {width_days} 天，以后期修订满 {min_edits} 次且当前无显式引注为条件。列出完整榜及核查结果、筛选后的榜和新增页号。",
        "Compare two {width_days}-day periods. Require at least {edit_count} in the later period and no explicit citations now. Show the full top {k} by view gain with flags, the top {k} after filtering first, and the new page IDs.",
        "Which page IDs enter the top {k} in view gain if we filter first? Give both rankings and flag every page on the unfiltered list. Use two {width_days}-day periods, at least {edit_count} in the later one and no explicit citations now.",
    ),
    "long_uncited": (
        "当前显式引注为零、源文至少 {min_bytes} 字节的页面中，最长的 {k} 页有哪些？列出页号、修订号和字节数。",
        "找出源文长度达到 {min_bytes} 字节又没有显式引注的页面。按长度降序给我前 {k} 页的页号、版本和长度。",
        "Which {k} pages are longest among those with no explicit citations and at least {min_bytes} source bytes? Show page and revision IDs and byte lengths.",
        "Find pages with zero explicit citations and at least {min_bytes} source bytes. List the {k} longest with page ID, revision ID and byte count.",
    ),
    "ref_distribution": (
        "按显式引注数统计页数，列出有页面的各档。未知和零分别算，正数以 {threshold} 次为界，达到界值归高档。",
        "显式引注未知、为零、大于零但少于 {threshold} 次、至少 {threshold} 次这几档各有多少页？略去空档。",
        "Count pages by explicit citations. Separate unknown and zero, then split positive counts at {threshold}, including the cutoff in the high group. Omit empty groups.",
        "How many pages have unknown, zero, positive but under {threshold}, or at least {threshold} explicit citations? Show populated groups only.",
    ),
    "filings/working_capital": (
        "报告期末为 {report_day} 的公司中，营运资本前 {k} 名有哪些？附申报号、流动资产和流动负债。",
        "按营运资本从高到低列出 {report_day} 期末前 {k} 家公司的申报号、两项流动指标和差额。",
        "For the period ending {report_day}, show the top {k} companies by working capital with accession numbers, current assets and current liabilities.",
        "Rank companies by working capital for the period ended {report_day}. Show the first {k} with each filing ID, both current balances and the difference.",
    ),
    "filings/ranked_evidence": (
        "请列出 {report_day} 期末营运资本前 {k} 名。逐份给出申报号、营运资本、总资产、总负债和引用该年报的问题数。",
        "看 {report_day} 期末营运资本最高的 {k} 家公司，按排名列出申报号和营运资本，再附同份年报的总资产、总负债和相关问题数。",
        "For the top {k} by working capital for the period ending {report_day}, give the filing ID, working capital, total assets, total liabilities and number of questions citing each filing.",
        "Show the working capital leaders for the period ended {report_day}, limited to {k}. Include each accession, working capital, total assets and liabilities, and the question count for that filing.",
    ),
    "filings/publication_batches": (
        "过去 {days} 天内有哪些年报原件或更正通知变得可读？按可读时刻和类型列出件数和涉及的公司数。",
        "回看最近 {days} 天，按可读批次分别统计年报和更正通知的数量与去重公司数。",
        "Over the last {day_count}, how many annual reports and amendment notices became available? Count notices and distinct companies by availability time and type.",
        "Give me the filing batches from the past {day_count}. Break down notice counts and distinct company counts by availability time and by annual filing or amendment.",
    ),
    "filings/latest_report": (
        "每家公司最新可读的年报是哪一份？列出代码、期末、申报号、可读时间和更正待查状态。",
        "逐公司列出最近一期可见年报的申报编号、股票代码、报告期末、可读时刻，以及是否有更正待查。",
        "Which annual report is the latest available for each company? Include ticker, period end, accession, availability time and pending amendments.",
        "List each company's latest visible annual filing with ticker, period end, accession, release time and amendment review status.",
    ),
    "filings/question_versions": (
        "按被引用的年报原件统计问题数、引用次数和已定位次数，标出是否仍为最新一期及是否有更正待查。",
        "哪些年报被问题引用了？按申报号给出问题、引用和定位数量，注明更正待查状态和是否为公司最新一期。",
        "For each cited annual filing, count questions, references and located references. Mark pending amendments and whether the filing is still the latest.",
        "Which annual reports do the questions cite? Give question, citation and match counts per accession, plus latest-report and amendment review flags.",
    ),
    "filings/period_coverage": (
        "按报告期末统计年报总数、更正待查数，以及总资产、总负债和营运资本各自可确定的份数。",
        "各期有多少可见年报，多少更正待查？分别统计能读出总资产、总负债和能算出营运资本的份数。",
        "By period end, count available reports, pending corrections and reports with known total assets, total liabilities and working capital separately.",
        "How many filings are visible for each period end? Show amendment holds and separate coverage counts for assets, liabilities and working capital.",
    ),
    "filings/asset_changes": (
        "逐公司比较最近两期总资产，列出两期期末、更正待查状态、金额及差额。缺少上期或金额的也保留。",
        "最近一期总资产比上一期变了多少？逐公司列出两期和更正状态，保留无法计算的公司，缺失金额留空。",
        "Compare each company's last two periods of total assets. Show periods, amendment holds, amounts and change, keeping incomplete companies.",
        "How have total assets changed from the prior period to the latest? Include both period ends, amounts and amendment flags even when a comparison is unavailable.",
    ),
    "filings/current_share": (
        "对可比公司，流动资产占总资产的比例最近一期比上期变化多少？列明两期，差值给出分子和公分母。",
        "逐家比较可计算的最近两期流动资产占比，按本期减上期列示分子与公分母，并注明期末。",
        "For comparable companies, how did current assets as a share of total assets change? Show both periods and the numerator and common denominator of the difference.",
        "Compare the current-assets-to-total-assets ratio over the last two periods where possible. Give both period ends and express latest minus prior as an exact fraction.",
    ),
    "filings/asset_brief": (
        "给我两张完整表。一张列各公司最新可见年报及更正状态，另一张比较最近两期总资产，保留缺项。",
        "请汇总每家公司的最新年报信息和更正标志，另列两期总资产、期末、待查状态和差额表，两张表都保留资料不全的公司。",
        "Give me two full tables, the latest filings and amendment flags by company, then the last two periods of total assets with changes and missing values retained.",
        "List the latest available annual report and amendment status for each company. Add a separate two-period asset comparison with changes and keep incomplete companies in both tables.",
    ),
}

_FOLLOW = {
    "rank_then_check": ("沿用刚才的口径，按现在的最新榜核对。", "Keep the same criteria and recompute the ranking as of now. "),
    "filings/ranked_evidence": ("还是刚才那个期末，用现在可见的年报重新排。", "Use the same period end and rank again with the filings available now. "),
}
_GROWTH = {"width_days": (3, 7), "k": (10, 20)}
_CHECK = dict(_GROWTH, min_edits=(1, 3))
_CAPITAL = {"report_day": ("2023-12-31", "2024-12-31"), "k": (5, 10)}
_SLOTS = {
    "growth_top": _GROWTH, "check_then_rank": _CHECK, "rank_then_check": _CHECK, "screen_comparison": _CHECK,
    "long_uncited": {"k": (10, 20), "min_bytes": (2048, 4096)}, "ref_distribution": {"threshold": (5, 10)},
    "filings/working_capital": _CAPITAL, "filings/ranked_evidence": _CAPITAL, "filings/publication_batches": {"days": (1, 7)},
}


def render(intent, params, language, variant, follow=False):
    if intent not in _TEXT or language not in DEFAULTS or type(variant) is not int or variant not in (0, 1):
        raise ValueError("Unknown question or wording")
    if type(follow) is not bool or (follow and intent not in _FOLLOW):
        raise ValueError("Unsupported continuation")
    slots = _SLOTS.get(intent, {})
    if not isinstance(params, dict) or slots.keys() != params.keys() or any(
        type(params[k]) is not type(values[0]) or params[k] not in values for k, values in slots.items()
    ):
        raise ValueError("Unrecognized typed parameters")
    values = params.copy()
    for key, name, unit in (("min_edits", "edit_count", "edit"), ("days", "day_count", "day")):
        if key in params:
            values[name] = f"{params[key]} {unit}" + ("" if params[key] == 1 else "s")
    index = int(language == "en")
    prefix = _FOLLOW[intent][index] if follow else ""
    return prefix + _TEXT[intent][index*2 + variant].format(**values)


def _dictionary():
    result = {}
    for intent in _TEXT:
        slots = _SLOTS.get(intent, {})
        for vals in product(*slots.values()):
            params = dict(zip(slots, vals))
            for lang, variant, follow in product(DEFAULTS, (0, 1), ((False, True) if intent in _FOLLOW else (False,))):
                key = lang, render(intent, params, lang, variant, follow)
                if key in result:
                    raise ValueError("Question collision", key)
                result[key] = intent, params
    return result


_REVERSE = _dictionary()


def parse(text, language):
    """Exact closed-set slot audit only. Never used to execute free-form user text."""
    try:
        intent, params = _REVERSE[language, text]
    except KeyError as exc:
        raise ValueError("Unrecognized controlled question") from exc
    return intent, params.copy()
