"""Additional rank-dependent questions. The coordinator supplies scope and clock."""
from itertools import product

from chain import language as previous
from unified import language as first


BRANCHES = {
    "growth_streak_detail": ["growth_top", "wiki_streak"],
    "growth_edit_overlap": ["growth_top", "wiki_edit_overlap"],
    "filings/capital_ratios": ["filings/working_capital", "filings/liquidity_for_reports"],
    "filings/capital_change": ["filings/working_capital", "filings/capital_change_for_reports"],
}

# Each request asks for the unmodified source ranking plus one detail table.
# These descriptions do not expose the membership or size of the actual result.
_DETAIL = {
    "wiki_streak": (
        "再按原榜顺序逐页比较两期同一日序的访问量。后期连续高于前期对应日的最长一段是哪几天？并列取最早一段，给出后期起止日期、含首尾的天数及段内增量之和。一天也没超过的页面日期留空，天数和增量均填零。",
        "上榜页的增长能持续几天？按原榜顺序逐页把两期按日序配对，后期减前期严格为正才算增长。列出后期最长连续增长段的首日、末日、天数和累计增量，同长取最早一段。没有增长日则日期留空，天数和增量都记零。",
        "For each page in rank order, pair days by position. Find the longest consecutive stretch when later views strictly exceeded the corresponding earlier values. Give the later start and end dates, inclusive day count and sum of gains. Prefer the earliest tie. With no gains, leave dates blank and report zero days and zero gain.",
        "How long did the gains last? Keep the original order. Per page, subtract earlier views from later views at each day position. For the longest run of strictly positive differences give the first and last dates in the later period, length in days and total gain. Take the earliest tied run. If none qualify, use null dates and zeros for length and gain.",
    ),
    "wiki_edit_overlap": (
        "按原榜顺序逐页配对两期同序日，计算后期减前期的访问差额。按后期当天有无修订分组，列两组各自的天数和差额总和，另列有修订且差额为正的天数。一天多次修订只算一天，没有日期的组总和留空。",
        "访问增长和修订在多少天同时出现？按原榜顺序逐页比较两期对应日。分别统计后期有修订和无修订的天数及各组访问增量之和，再报有修订且访问量高于前期对应日的天数。修订按天去重，空组的增量留空。",
        "In rank order, pair days by position for each page. Group later days by whether the page was edited that day. Report days and summed later minus earlier views in each group, plus days with both an edit and a positive change. Count an edited day once. Leave sums blank for empty groups.",
        "How often did edits coincide with gains? For each page in the original order, compare corresponding days. Count later days with edits and without edits, and sum the paired view differences in each group. Also count edited days beating the earlier value. Count multiple edits on one day once. Use a null sum for an empty group.",
    ),
    "filings/liquidity_for_reports": (
        "再按原榜顺序对每个申报号列两项比例，营运资本占总资产的比重、流动负债占总负债的比重。分别用原始美元金额给出分子和分母。某项缺数或分母不为正时，仅将该项的分子分母都留空。",
        "我想了解榜上公司的资金结构。按原榜顺序查同份年报，给出营运资本除以总资产、流动负债除以总负债的两组原始美元分子和分母，保留精确值。各项单独核对，缺金额或分母小于等于零的那一对留空。",
        "For each exact accession in rank order, show working capital over total assets and current liabilities over total liabilities. Give the original USD numerator and denominator for each ratio. If either amount is missing or the denominator is nonpositive, leave both fields of that ratio blank. Evaluate the ratios independently.",
        "Use each ranked filing in the original order to compare two shares, working capital as a share of total assets and current liabilities as a share of total liabilities. Return the unrounded USD amounts as numerator and denominator pairs. Blank only the affected pair if an amount is missing or the denominator is zero or negative.",
    ),
    "filings/capital_change_for_reports": (
        "按原榜顺序，把每份年报和同公司当前可见、期末严格早于它的最近一期年报比较。列上期申报号、期末及流动资产、流动负债、营运资本三项本期减上期的美元差额。更正待核时金额视为缺失，不跳期。缺哪项就空哪项差额，没有上期也保留。",
        "再看榜内公司的营运资本变化。按原榜顺序，逐份找同公司可见年报中期末在该期之前且最近的一份，给出上期申报号和期末。分别算流动资产、流动负债和营运资本本期比上期增减多少美元。更正待核也不改用更早报告，待核金额算缺项，只将无法计算的差额留空。没有上期的行照列。",
        "In rank order, compare each filing to the same company’s visible annual report with the nearest strictly earlier period end. Give the prior accession and period end, and current minus prior USD changes in current assets, current liabilities and working capital. Treat amounts under amendment review as missing without skipping periods. Leave unavailable differences blank and retain companies with no predecessor.",
        "For every ranked accession in its original order, find that company’s latest visible annual period ending before this one. Show the preceding filing ID and period end. Subtract its current assets, current liabilities and working capital from this report’s respective amounts in USD. Never skip a period under amendment review. Treat its balances as unknown. Keep rows with no prior report and leave only uncomputable changes null.",
    ),
}

_SLOTS = {intent: first._SLOTS[source] for intent, (source, _) in BRANCHES.items()}


def render(intent, params, lang, variant):
    if intent not in BRANCHES:
        raise ValueError("Unknown ranked task")
    source, detail = BRANCHES[intent]
    first.render(source, params, lang, variant)  # Validate the exact public source slots.
    index = 2 * int(lang == "en") + variant
    return previous._RANK[source][index].format(**params) + _DETAIL[detail][index]


def _dictionary():
    result = {}
    for intent, slots in _SLOTS.items():
        for values in product(*slots.values()):
            params = dict(zip(slots, values))
            for lang, variant in product(("zh", "en"), (0, 1)):
                key = lang, render(intent, params, lang, variant)
                if key in result or key in previous._REVERSE:
                    raise ValueError("Ambiguous question", key)
                result[key] = intent, params
    return result


_REVERSE = _dictionary()


def parse(text, lang):
    try:
        intent, params = _REVERSE[lang, text]
    except KeyError as exc:
        raise ValueError("Unknown ranked question") from exc
    return intent, params.copy()
