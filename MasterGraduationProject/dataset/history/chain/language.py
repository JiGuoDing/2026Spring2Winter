"""Controlled requests that need the identities and order of a preceding ranking.

The outer generator supplies the authorized population and clock. No answer IDs
or result counts are available when the text is generated.
"""
from itertools import product

from unified import language as first


BRANCHES = {
    "growth_calendar": ["growth_top", "wiki_calendar"],
    "growth_contribution": ["growth_top", "wiki_contribution"],
    "growth_edits": ["growth_top", "wiki_edits"],
    "filings/capital_balance": ["filings/working_capital", "filings/balance_for_reports"],
    "filings/capital_citations": ["filings/working_capital", "filings/citations_for_reports"],
}

# The rank is a requested deliverable. A downstream task may not silently
# narrow, refill or reorder that list based on what it finds.
_RANK = {
    "growth_top": (
        "比较连续两期，每期 {width_days} 天，只看每天都有访问记录的页面。按后期减前期列访问增量前 {k} 页，附页号、两期总量和差额，同分按页号升序。",
        "请列出相邻两个 {width_days} 天时段的访问增量榜。逐日记录齐全的页面按后期总量减前期总量降序取前 {k} 个，同分时小页号优先。给出页号、两期访问量和增量。",
        "Compare two consecutive {width_days}-day periods using pages observed every day. Show the top {k} by later minus earlier views, with page IDs, both totals and the difference. Break ties by lower page ID. ",
        "Rank pages with complete daily observations over two adjacent {width_days}-day periods. List the {k} largest signed changes in views, later minus earlier, with page IDs and both totals. Use ascending page ID for ties. ",
    ),
    "filings/working_capital": (
        "请列出 {report_day} 期末营运资本前 {k} 名。流动资产和流动负债均可读才参加，按前者减后者降序，同分按公司编号升序。附公司编号、申报号、两项金额和差额。",
        "看期末为 {report_day} 的年报，哪 {k} 家公司的营运资本最高？只排流动资产和流动负债都已知的公司，按两者之差从大到小列出公司编号、申报号、原值和差额，并列时编号小的优先。",
        "Show the top {k} companies by working capital for the period ended {report_day}. Require known current assets and current liabilities. Rank by the former minus the latter, then lower CIK. Give CIK, accession, both amounts and the difference. ",
        "For the period ending {report_day}, which {k} companies have the most working capital? Use only reports with both current balances. Sort by current assets minus current liabilities descending, then CIK ascending. Include CIK, accession, the two balances and the difference. ",
    ),
}

_DETAIL = {
    "wiki_calendar": (
        "我想看增长集中在哪些日子。按原榜顺序逐页展开两期的每日访问量，日期从早到晚，标明属于前期还是后期。",
        "再按原榜顺序给每个上榜页面列一份访问日历，按日期升序列两期每一天的访问量及所属时段。",
        "To see when the growth occurred, follow the ranking and show each listed page’s daily views across both periods in date order. Label each day as earlier or later.",
        "Add a daily view calendar for each ranked page in the original order. Include every date from both periods, earliest first, with its period and view count.",
    ),
    "wiki_contribution": (
        "再按原榜顺序逐页比较两期对应日的访问量。给出增量最大的一对日期、该对增量和去掉这对后的剩余增量，并列取最早一对。另列后期比前期增加和减少的配对天数。",
        "哪些日子对榜内页的增量贡献最大？按原榜顺序逐页将两期同一日序配对，列出差额最大的一对日期、差额和剔除该对后的净增量，同值取最早一对。分别统计增长和下降的对数。",
        "For each ranked page in order, pair days by position across periods. Give both dates of the largest signed increase, its value and the net change excluding that pair. Take the earliest pair on ties. Count positive and negative pairs separately.",
        "Which paired dates contributed most on each listed page? Keep the original ranking. Match days by position and report both dates of the largest later minus earlier difference, that difference and the remaining change. Prefer the earliest tie. Count pairs with gains and with losses.",
    ),
    "wiki_edits": (
        "再按原榜顺序逐页列出前后两期各自的修订次数、两期合计有修订的不同 UTC 日期数，以及整个窗口首次和末次修订的 UTC 时刻。没有修订的页面保留，三项计数填零、时刻留空。",
        "我想核对上榜页的编辑活动。逐页按原榜顺序给出两期各自的修订数、全窗口修订天数和首末修订时间，均按 UTC 统计。没修订的页也列出，计数为零，时间留空。",
        "In rank order, give each listed page’s edit counts for the two periods separately, distinct UTC days with edits across both, and first and last UTC edit times in the full window. Keep pages with no edits, with three zeros and blank times.",
        "How active were the ranked pages? Keep the list in order. Per page give revisions in each period, days edited across the whole window and the first and last edit timestamps, all in UTC. For unedited pages keep zero counts and null timestamps.",
    ),
    "filings/balance_for_reports": (
        "按原榜顺序核对同一申报号的总资产和总负债，并列出总资产减总负债的差额，金额用美元。保留缺项，任一金额缺失时差额留空。",
        "再依原榜次序逐份查看榜上申报号对应的资产负债表。给出美元总资产、总负债和两者之差。资料不全也保留，缺一项就不算差额。",
        "For those exact accessions in rank order, give total assets, total liabilities and assets minus liabilities in USD. Keep incomplete rows and leave the difference blank if either amount is missing.",
        "Check the balance sheet of each listed filing in the original order, using the same accession number. Report total assets and liabilities in USD and subtract liabilities from assets. Retain missing amounts and leave the difference null if either is unavailable.",
    ),
    "filings/citations_for_reports": (
        "按原榜顺序逐份核对这些申报号。按期末看，各份年报现在还是该公司最新可读的一期吗？同时列出固定题库引用该报告的问题数、总引用条数和已定位条数。无引用的报告保留，三项填零。",
        "再查榜上每个申报号对应的年报是否仍为公司期末最近的可见年报。按原榜顺序列出这一标志，以及固定题库中相关问题数、引用总次数和定位成功次数。没有引用也要列出，计数为零。",
        "For each exact accession in rank order, is it still the company’s latest visible annual filing by period end? Count questions citing it in the fixed question bank, total citations and located citations. Retain uncited reports with three zeros.",
        "Check every listed filing by accession in the original order. Mark whether it is still the latest visible annual report for the company by period end. Show distinct citing questions, total references and located references in the fixed question bank. Keep uncited reports with zero counts.",
    ),
}

_SLOTS = {intent: first._SLOTS[source] for intent, (source, _) in BRANCHES.items()}


def render(intent, params, lang, variant):
    if intent not in BRANCHES:
        raise ValueError("Unknown ranked task")
    source, detail = BRANCHES[intent]
    # Apply the exact slot and variant checks of the stand-alone ranking.
    first.render(source, params, lang, variant)
    index = 2 * int(lang == "en") + variant
    return _RANK[source][index].format(**params) + _DETAIL[detail][index]


def _dictionary():
    result = {}
    for intent, slots in _SLOTS.items():
        for values in product(*slots.values()):
            params = dict(zip(slots, values))
            for lang, variant in product(("zh", "en"), (0, 1)):
                key = lang, render(intent, params, lang, variant)
                if key in result:
                    raise ValueError("Ambiguous question", key)
                result[key] = intent, params
    return result


_REVERSE = _dictionary()


def parse(text, lang):
    """Recover only the requested task and source slots, never execution context."""
    try:
        intent, params = _REVERSE[lang, text]
    except KeyError as exc:
        raise ValueError("Unknown ranked question") from exc
    return intent, params.copy()
