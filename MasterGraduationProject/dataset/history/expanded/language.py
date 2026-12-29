"""Closed bilingual question vocabulary for the expanded, ordered workload.

The caller supplies the observation list, snapshot date, permissions and time
bounds. Here we audit the question body, including its requested window size.
This is not an interpreter for arbitrary natural language.
"""

from itertools import product
import json
from pathlib import Path
from string import Formatter

from unified import language as legacy

from .language_pages import TEXT as PAGES
from .language_relations import TEXT as RELATIONS
from .language_revisions import TEXT as REVISIONS


_TEXT = PAGES | RELATIONS | REVISIONS
_LANGUAGES = ("zh", "en")
_VALUES = {
    "width_days": (3, 7),
    "k": (10, 20),
    "prefix": ("A", "S"),
    "min_days": (2,),
    "min_members": (2, 3),
    "threshold": (5, 10),
    "min_bytes": (2048, 4096),
}


def _contracts():
    path = Path(__file__).resolve().parents[1] / "business/catalog/catalog.json"
    entries = json.loads(path.read_bytes())["entries"]
    slots, paired = {}, set()
    for intent, wordings in _TEXT.items():
        fields = entries[intent]["inputs"].keys()
        names = fields - {"start", "split", "stop"}
        if len(wordings) != 4 or any(
            {key for _, key, _, _ in Formatter().parse(text) if key is not None} != names
            for text in wordings
        ):
            raise ValueError(f"Template fields disagree with SQL for {intent}")
        if "start" in fields:
            names.add("width_days")
        if "split" in fields:
            paired.add(intent)
        slots[intent] = {name: _VALUES[name] for name in sorted(names)}
    return slots, paired


_SLOTS, _PAIRED = _contracts()


def _period(intent, params, language):
    if "width_days" not in params:
        return ""
    width = params["width_days"]
    if intent in _PAIRED:
        return (f"比较相邻两个 {width} 天的时段。" if language == "zh"
                else f"Compare two consecutive {width}-day periods. ")
    return (f"看整个 {2 * width} 天的窗口。" if language == "zh"
            else f"Use the full {2 * width}-day window. ")


def render(intent, params, language, variant, follow=False):
    """Render a question body. Only the two existing follow-up intents are allowed."""
    if intent not in _TEXT:
        return legacy.render(intent, params, language, variant, follow)
    if language not in _LANGUAGES or type(variant) is not int or variant not in (0, 1):
        raise ValueError("Unknown question language or wording")
    if follow is not False:
        raise ValueError("Unsupported continuation")
    slots = _SLOTS[intent]
    if not isinstance(params, dict) or params.keys() != slots.keys() or any(
        type(params[name]) is not type(values[0]) or params[name] not in values
        for name, values in slots.items()
    ):
        raise ValueError("Unrecognized typed parameters")
    body = _TEXT[intent][2 * _LANGUAGES.index(language) + variant]
    return _period(intent, params, language) + body.format(**params)


def _dictionary():
    reverse = {}
    for intent, slots in _SLOTS.items():
        for values in product(*slots.values()):
            params = dict(zip(slots, values))
            for language, variant in product(_LANGUAGES, (0, 1)):
                key = language, render(intent, params, language, variant)
                if key in reverse:
                    raise ValueError("Question collision", key)
                reverse[key] = intent, params
    return reverse


_REVERSE = _dictionary()


def parse(text, language):
    """Audit an exact question body, excluding the caller's object and date labels."""
    known = _REVERSE.get((language, text))
    if known is None:
        return legacy.parse(text, language)
    intent, params = known
    return intent, params.copy()
