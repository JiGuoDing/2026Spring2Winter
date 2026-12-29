"""Reversible bilingual question bodies for live February observations.

The caller labels the observation list, clock and access scope. Current source
relationships are distinct from the opening categories used to select pages.
Only closed, typed combinations are accepted, including for both-table tasks.
"""

from itertools import product

from expanded import language as base
from unified import language as first
from .language_briefs import BRIEFS, TEXT


_VALUES = base._VALUES
_SLOTS = dict(base._SLOTS)
for _intent, _steps in BRIEFS.items():
    _names = set().union(*(set((base._SLOTS | first._SLOTS)[step]) for step in _steps))
    _SLOTS[_intent] = {key: _VALUES[key] for key in sorted(_names)}

# New task-specific context replaces the old opening-only assumptions. Do not
# infer category or link membership from a page's earlier, readable revision.
_CATEGORY = ("只认提问时源文的显式分类，源文未知不沿用旧分类。",
             "Use only explicit categories at request arrival. Never carry over old categories for unknown sources. ")
_LINK = ("取提问时的显式链接，源文未知不沿用旧链接。按期初标题精确匹配。",
         "Use explicit links at request arrival, without carrying forward links from unknown sources. Match opening titles exactly. ")
_BOTH = ("分类和链接均取提问时源文的显式标记，源文未知不沿用旧标记。",
         "Read explicit categories and links at request arrival. Do not substitute earlier tags for missing source data. ")
_CELL = ("按期初页号和标题核对访问记录，缺测不补零。",
         "Check views against opening IDs and titles. Do not replace missing observations with zero. ")
_PARENT = ("使用修订当时的直接父子版本，缺项保持未知。",
           "Use the direct parent and child for each revision. Keep missing values unknown. ")

_CONTEXT = {
    **dict.fromkeys(("category_counts", "extended/category_overlap", "extended/singleton_categories",
                     "relations/category_exclusive", "relations/topic_edit_concentration", "relations/topic_visits",
                     "audience/fragile_categories", "audience/leader_peers", "topics_brief"), _CATEGORY),
    **dict.fromkeys(("relations/edge_reach", "relations/leader_link_evidence", "relations/reciprocal_links",
                     "relations/two_hop_gap", "audience/leader_sources"), _LINK),
    **dict.fromkeys(("shared_links", "relations/shared_targets"), _BOTH),
    **dict.fromkeys(("extended/daily_coverage", "extended/edited_missing", "extended/unmatched_runs",
                     "coverage_brief"), _CELL),
    **dict.fromkeys(("revisions/attention_on_change", "revisions/byte_turnover", "revisions/citation_transitions",
                     "revisions/direction_matrix", "revisions/length_boundary", "revisions/linked_reversals",
                     "revisions/longest_revision_gap"), _PARENT),
    "extended/category_uncited": (
        "只用提问时的显式分类和引注，源文未知不沿用旧值。",
        "Use explicit categories and citations at request arrival. Never fill gaps from earlier versions. ",
    ),
    "extended/link_prefix": (
        "只看提问时源文中的显式链接，源文未知不沿用旧链接。",
        "Use only explicit links at request arrival. Never carry over links from an earlier version when source is unknown. ",
    ),
}

# The original byte bands did not have an unknown-length group.
_OVERRIDES = {
    "extended/ref_per_size": (
        "按提问时源文长度分为不足 {min_bytes} 字节、达到或超过该值、长度未知三档。各档列出页数和显式引注已知页数，仅对引注已知页合计引注数和已知字节数。缺项不沿用旧值，全未知的合计留空。",
        "用提问时的版本按是否达到 {min_bytes} 字节分组，长度未知单列，缺项不沿用旧值。列各组总页数、显式引注已知页数，以及引注已知页的引注和字节总量，无已知值的总量留空。",
        "Group source lengths at request arrival into below {min_bytes} bytes, at least that many, and unknown length. Count pages and pages with known explicit citations per band. Sum citations and available bytes only for the latter. Do not use earlier values. Leave wholly unknown totals blank.",
        "At request arrival, split pages at {min_bytes} source bytes, including equality in the upper band. Give unknown lengths their own group. Show all and citation-known page counts per group, plus citation and byte totals for citation-known pages only. Keep missing totals null and never carry forward old data.",
    ),
    "relations/category_exclusive": (
        "先按全部分类认定只属于一类的页面。再保留至少有 {min_members} 个不同成员页的分类，按独占页数取前 {k} 名，列出总成员数和独占页数。",
        "哪些分类的独占页面最多？先检查每页是否只有一个分类，再把成员达到 {min_members} 页的分类按独占页数排前 {k} 名，给出全部成员数和独占数。",
        "Determine exclusive membership across all categories first. Among categories with at least {min_members} distinct members, give the top {k} by exclusive pages, with total and exclusive counts.",
        "Which {k} categories have the most pages belonging only to them? Check exclusivity before filtering to categories of at least {min_members} pages. Show total and exclusive member counts.",
    ),
}


def render(intent, params, language, variant, follow=False):
    """The two previously supported follow-ups keep their original wording."""
    if intent in BRIEFS:
        slots = _SLOTS[intent]
        if (language not in ("zh", "en") or type(variant) is not int or variant not in (0, 1)
                or follow is not False or not isinstance(params, dict) or params.keys() != slots.keys()
                or any(type(params[k]) is not type(v[0]) or params[k] not in v for k, v in slots.items())):
            raise ValueError("Invalid two-table question parameters")
        body = TEXT[intent][2 * int(language == "en") + variant].format(**params)
        if intent in ("editing_brief", "coverage_brief"):
            body = base._period(intent, params, language) + body
    else:
        body = base.render(intent, params, language, variant, follow)
        if intent in _OVERRIDES:
            body = _OVERRIDES[intent][2 * int(language == "en") + variant].format(**params)
    return _CONTEXT.get(intent, ("", ""))[int(language == "en")] + body


def _dictionary():
    reverse = {}
    for intent, slots in _SLOTS.items():
        for values in product(*slots.values()):
            params = dict(zip(slots, values))
            for language, variant in product(("zh", "en"), (0, 1)):
                key = language, render(intent, params, language, variant)
                if key in reverse:
                    raise ValueError("Question collision", key)
                reverse[key] = intent, params
    return reverse


_REVERSE = _dictionary()


def parse(text, language):
    """Do not accept stale earlier templates for the updated contracts."""
    if (language, text) in _REVERSE:
        name, params = _REVERSE[language, text]
        return name, params.copy()
    return first.parse(text, language)
