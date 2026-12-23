"""Stage 2 Formal External-Validity Experiment: BIRD dev (1,534 Qs, 11 SQLite DBs).

Evaluates reuse-consistency verification in a public database QA setting under a strict
DB-level split:
  - Rule-development DBs (4 DBs, 533 Qs): california_schools, codebase_community,
    european_football_2, superhero
  - Held-out formal-evaluation DBs (7 DBs, 1,001 Qs): card_games, debit_card_specializing,
    financial, formula_1, student_club, thrombosis_prediction, toxicology

Online decision functions receive ONLY:
  (question_text, db_id, public_schema_from_dev_tables_json, question_embedding)
Gold SQL, evidence, difficulty labels, and SQLite execution outputs are NEVER passed to
online decision functions. An executable label-permutation / blanking invariance test
verifies zero leakage on every run.

Reuses cached SQLite DBs, dev.json, dev_tables.json, and BGE-small-en-v1.5 embeddings
from scratch/ext_val_cache/bird/ without re-downloading or re-encoding.
"""
from __future__ import annotations

import json
import math
import random
import re
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

CACHE = Path(
    r"C:\Users\48520\.gemini\antigravity\brain\a2c6b52f-76f4-4486-9ca3-d26621cd11d7\scratch\ext_val_cache\bird"
)
DEV_ROOT = CACHE / "dev_raw" / "dev_20240627"
EMB_PATH = CACHE / "dev_bge_en_embeddings.npz"
OUT_DIR = Path(__file__).resolve().parent

DEV_DBS = frozenset(
    {
        "california_schools",
        "codebase_community",
        "european_football_2",
        "superhero",
    }
)
EVAL_DBS = frozenset(
    {
        "card_games",
        "debit_card_specializing",
        "financial",
        "formula_1",
        "student_club",
        "thrombosis_prediction",
        "toxicology",
    }
)

STATIC_THRESHOLDS = (0.80, 0.85, 0.88, 0.90, 0.92)
SEQ_SEEDS = 20
SEQ_BASE_SEED = 20261223
PRIMARY_THR = 0.85
SECONDARY_THR = 0.88

# ---------------------------------------------------------------------------
# Offline SQLite execution & result normalization (OFFLINE EVALUATION ONLY)
# ---------------------------------------------------------------------------


def has_top_level_keyword(sql: str, kw: str) -> bool:
    s = re.sub(r"'(?:''|[^'])*'", " ", sql)
    s = re.sub(r'"(?:""|[^"])*"', " ", s)
    depth = 0
    top_chars = []
    for ch in s:
        if ch == "(":
            depth += 1
            top_chars.append(" ")
        elif ch == ")":
            depth = max(0, depth - 1)
            top_chars.append(" ")
        elif depth == 0:
            top_chars.append(ch)
        else:
            top_chars.append(" ")
    return re.search(rf"\b{kw}\b", "".join(top_chars), flags=re.IGNORECASE) is not None


def norm_cell(v: Any) -> tuple[str, Any]:
    if v is None:
        return ("NULL", None)
    if isinstance(v, bool):
        return ("BOOL", int(v))
    if isinstance(v, (int, float)):
        fv = float(v)
        if math.isnan(fv) or math.isinf(fv):
            return ("FLOAT_SPECIAL", str(v))
        return ("NUM", round(fv, 6))
    if isinstance(v, bytes):
        return ("BYTES", v.hex())
    return ("STR", str(v))


def exec_sql_signature(conn: sqlite3.Connection, sql: str, timeout_s: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s

    def progress() -> int:
        return 1 if time.monotonic() > deadline else 0

    conn.set_progress_handler(progress, 10000)
    try:
        cur = conn.execute(sql)
        rows = cur.fetchmany(20001)
        truncated = len(rows) > 20000
        if truncated:
            rows = rows[:20000]
        ncols = len(cur.description) if cur.description else 0
    except sqlite3.OperationalError as exc:
        msg = str(exc).lower()
        return {"status": "timeout" if "interrupted" in msg else "error", "error": str(exc)[:180]}
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:180]}
    finally:
        conn.set_progress_handler(None, 0)

    has_order = has_top_level_keyword(sql, r"ORDER\s+BY")
    has_limit = has_top_level_keyword(sql, r"LIMIT")
    nondet_limit = bool(has_limit and not has_order)

    norm_rows = [tuple(norm_cell(c) for c in r) for r in rows]
    ordered_sig = (ncols, tuple(norm_rows))
    multiset_sig = (ncols, tuple(sorted(norm_rows, key=str)))

    is_empty = len(rows) == 0
    is_scalar_01n = (
        len(rows) == 1
        and ncols == 1
        and (
            rows[0][0] is None
            or (
                isinstance(rows[0][0], (int, float))
                and float(rows[0][0]) in (0.0, 1.0)
            )
        )
    )
    sample_preview = [list(r) for r in rows[:3]]
    return {
        "status": "ok",
        "truncated": truncated,
        "nrows": len(rows),
        "ncols": ncols,
        "has_order": has_order,
        "nondet_limit": nondet_limit,
        "is_empty": is_empty,
        "is_scalar_01n": is_scalar_01n,
        "sig": ordered_sig if has_order else multiset_sig,
        "sig_kind": "ordered" if has_order else "multiset",
        "preview": sample_preview,
    }


def classify_pair(ra: dict[str, Any], rb: dict[str, Any]) -> str:
    if ra["status"] != "ok" or rb["status"] != "ok":
        return "unexec"
    if ra["truncated"] or rb["truncated"]:
        return "truncated"
    if ra["nondet_limit"] or rb["nondet_limit"]:
        return "nondet_limit"
    if ra["sig_kind"] == rb["sig_kind"]:
        equal = ra["sig"] == rb["sig"]
    else:
        equal = ra["ncols"] == rb["ncols"] and sorted(ra["sig"][1], key=str) == sorted(rb["sig"][1], key=str)
    if not equal:
        return "conflict"
    if ra["is_empty"] and rb["is_empty"]:
        return "match_degenerate_empty"
    if ra["is_scalar_01n"] and rb["is_scalar_01n"]:
        return "match_degenerate_01n"
    return "match_nondegenerate"


def is_decidable(cls: str) -> bool:
    return cls in ("conflict", "match_nondegenerate", "match_degenerate_empty", "match_degenerate_01n")


def is_match(cls: str) -> bool:
    return cls in ("match_nondegenerate", "match_degenerate_empty", "match_degenerate_01n")


# ---------------------------------------------------------------------------
# Online domain-agnostic English verifier (ONLINE INPUTS ONLY: question + schema)
# Mirrors Section 1.2.1:
#   (1) sim_only: cosine similarity >= thr
#   (2) sim_param: + structured key parameters (query mode, numbers/top-k,
#       quoted literals, negation/grouping/direction modifiers)
#   (3) sim_param_schema: + public-schema entity/attribute & capitalized
#       named-entity consistency (uses ONLY dev_tables.json)
# ---------------------------------------------------------------------------

STOP_WORDS = frozenset(
    {
        "a", "an", "the", "of", "in", "on", "at", "to", "for", "from", "by",
        "with", "and", "or", "is", "are", "was", "were", "be", "been", "being",
        "do", "does", "did", "have", "has", "had", "that", "which", "who", "whom",
        "whose", "what", "where", "when", "why", "how", "this", "these", "those",
        "it", "its", "their", "his", "her", "all", "any", "some", "there", "here",
        "as", "than", "then", "if", "so", "into", "out", "up", "down", "about",
        "please", "give", "list", "show", "find", "tell", "me", "us", "get",
        "provide", "indicate", "state", "mention", "return", "output", "write",
        "many", "much", "number", "count", "total", "among", "only", "also",
    }
)

# Common English words that may be capitalized mid-sentence without naming a distinct entity
CAP_IGNORE = frozenset(
    {
        "I", "What", "Which", "Who", "Where", "When", "How", "Why", "List", "Give",
        "Show", "Find", "Name", "Indicate", "Provide", "Please", "State", "Tell",
        "Calculate", "Count", "Compute", "Return", "Among", "For", "In", "On", "At",
        "By", "Of", "To", "From", "With", "The", "A", "An", "Is", "Are", "Was",
        "Were", "Do", "Does", "Did", "If", "Also", "Note", "No", "Yes", "Not",
        "True", "False", "AND", "OR", "NOT", "ID", "API", "URL", "AVG", "SUM",
        "MAX", "MIN", "COUNT", "SQL", "AVG",
    }
)

GENERIC_SCHEMA_TOKENS = frozenset(
    {
        "id", "code", "name", "title", "type", "value", "date", "time", "year",
        "month", "day", "num", "number", "count", "total", "avg", "average",
        "min", "max", "flag", "status", "desc", "description", "info", "data",
        "key", "idx", "index", "text", "url", "no", "is", "has", "of", "the",
        "in", "for", "and", "or", "to", "by", "at", "from", "with", "per",
    }
)

# Domain-agnostic antonym/direction pairs (only trigger when one side has A and the other has B)
DIRECTION_PAIRS = (
    ({"highest", "max", "maximum", "most", "largest", "biggest", "greatest", "tallest", "longest", "best", "top"},
     {"lowest", "min", "minimum", "least", "smallest", "shortest", "worst", "bottom"}),
    ({"ascending", "asc", "increasing"}, {"descending", "desc", "decreasing"}),
    ({"older", "oldest", "earlier", "earliest", "before", "prior"},
     {"younger", "youngest", "later", "latest", "after", "newest"}),
    ({"above", "over", "greater", "higher", "more", "exceed", "exceeds", "exceeded", "at least"},
     {"below", "under", "less", "lower", "fewer", "at most"}),
    ({"male", "men", "man", "boy", "boys", "he", "his"},
     {"female", "women", "woman", "girl", "girls", "she", "her"}),
    ({"fast", "faster", "fastest"}, {"slow", "slower", "slowest"}),
    ({"positive", "increase", "increased", "gain", "gained", "win", "wins", "won"},
     {"negative", "decrease", "decreased", "loss", "lost", "lose", "loses"}),
    ({"first", "initial", "earliest"}, {"last", "final", "latest"}),
)

NEG_RE = re.compile(r"\b(?:not|never|no|none|without|except|exclude|excluding|excluded|non-\w+|neither|nor)\b", re.I)
GROUP_RE = re.compile(r"\b(?:for each|per\s+\w+|each\s+\w+|grouped by|by each|respectively)\b", re.I)
NUM_RE = re.compile(r"(?<![A-Za-z0-9_])(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?:\s*(?:%|percent|cm|kg|m|km|usd|eur|years?|yrs?|days?|months?|hours?|hrs?|minutes?|mins?))?(?![A-Za-z0-9_])", re.I)
QUOTED_RE = re.compile(r"""(?:"([^"]{1,80})"|'([^']{1,80})')""")
ORDINAL_TOP_RE = re.compile(r"\b(?:top|first|last|bottom)\s+(\d+)\b", re.I)
DIFF_RE = re.compile(r"\b(?:difference|differ|compare|comparison|between\b.+\band\b|more than|less than|change in|gap)\b", re.I)
RATIO_RE = re.compile(r"\b(?:percentage|percent|ratio|proportion|fraction|rate|share)\b|%", re.I)
AVG_RE = re.compile(r"\b(?:average|avg|mean)\b", re.I)
SUM_RE = re.compile(r"\b(?:total|sum|altogether|combined|overall sum)\b", re.I)
COUNT_RE = re.compile(r"\b(?:how many|number of|count of|total number|how much)\b", re.I)
DISTINCT_RE = re.compile(r"\b(?:distinct|unique|different)\b", re.I)
MAX_RE = re.compile(r"\b(?:highest|most|maximum|max|largest|biggest|greatest|tallest|longest|oldest|newest|latest|best|top\s+\d+)\b", re.I)
MIN_RE = re.compile(r"\b(?:lowest|least|minimum|min|smallest|shortest|youngest|earliest|worst|bottom\s+\d+)\b", re.I)
BOOL_RE = re.compile(r"^\s*(?:is|are|was|were|do|does|did|can|could|has|have|had)\b", re.I)
LIST_RE = re.compile(r"\b(?:list|name|names|titles?|emails?|addresses?|phone|ids?|codes?|show|give|which|who|what are|display)\b", re.I)


def singularize(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("es") and tok[-3] in "sxzho":
        return tok[:-2]
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def split_ident(name: str) -> list[str]:
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    s = re.sub(r"[^A-Za-z0-9]+", " ", s).lower()
    return [singularize(t) for t in s.split() if len(t) >= 2]


def build_schema_index(tables_json: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Precompute normalized phrase & distinctive-token sets from public dev_tables.json."""
    index: dict[str, dict[str, Any]] = {}
    for entry in tables_json:
        db_id = entry["db_id"]
        phrases: dict[str, str] = {}
        # Column phrases (natural + original)
        col_orig = entry.get("column_names_original", [])
        col_nat = entry.get("column_names", [])
        tbl_orig = entry.get("table_names_original", [])
        tbl_nat = entry.get("table_names", [])

        for idx, (t_idx, c_name) in enumerate(col_orig):
            if t_idx < 0 or c_name == "*":
                continue
            canon = f"col:{t_idx}.{c_name.lower()}"
            for raw in (c_name, col_nat[idx][1] if idx < len(col_nat) else ""):
                toks = split_ident(raw)
                if not toks:
                    continue
                phrase = " ".join(toks)
                if phrase in ("id", "name", "type", "code", "date", "value", "text", "url", "no"):
                    continue
                if len(phrase) >= 3:
                    phrases[phrase] = canon
                # Distinctive single non-generic tokens (>= 4 chars) only when unambiguous
        # Compute unambiguous column phrase -> canonical name (keep natural phrase strings)
        attr_terms: set[str] = set()
        for idx, (t_idx, c_name) in enumerate(col_orig):
            if t_idx < 0 or c_name == "*":
                continue
            for raw in (c_name, col_nat[idx][1] if idx < len(col_nat) else ""):
                toks = [t for t in split_ident(raw) if t not in GENERIC_SCHEMA_TOKENS]
                if not toks:
                    continue
                p = " ".join(toks)
                if len(p) >= 4:
                    attr_terms.add(p)
                for t in toks:
                    if len(t) >= 5:
                        attr_terms.add(t)
        table_terms: set[str] = set()
        for raw in list(tbl_orig) + list(tbl_nat):
            toks = [t for t in split_ident(raw) if t not in GENERIC_SCHEMA_TOKENS]
            if not toks:
                continue
            p = " ".join(toks)
            if len(p) >= 3:
                table_terms.add(p)
            for t in toks:
                if len(t) >= 4:
                    table_terms.add(t)
        # Keep unique strings sorted longest-first for greedy phrase matching
        index[db_id] = {
            "attr_terms": sorted(attr_terms, key=lambda s: (-len(s), s)),
            "table_terms": sorted(table_terms, key=lambda s: (-len(s), s)),
        }
    return index


def extract_query_modes(q_low: str) -> frozenset[str]:
    modes: set[str] = set()
    if BOOL_RE.search(q_low):
        modes.add("BOOL")
    if RATIO_RE.search(q_low):
        modes.add("RATIO")
    if AVG_RE.search(q_low):
        modes.add("AVG")
    if SUM_RE.search(q_low) and not COUNT_RE.search(q_low):
        modes.add("SUM")
    if COUNT_RE.search(q_low):
        modes.add("COUNT")
    if MAX_RE.search(q_low):
        modes.add("MAX")
    if MIN_RE.search(q_low):
        modes.add("MIN")
    if DIFF_RE.search(q_low):
        # Only mark DIFF for explicit difference/compare, not mere "more than" filter
        if re.search(r"\b(?:difference|differ|compare|comparison|gap)\b", q_low):
            modes.add("DIFF")
    # Distinguish pure scalar count vs listing/entity projection when neither AVG/RATIO/SUM is primary
    if "COUNT" not in modes and "AVG" not in modes and "RATIO" not in modes and "SUM" not in modes and "BOOL" not in modes:
        if LIST_RE.search(q_low):
            modes.add("SELECT")
    return frozenset(modes)


def extract_numbers(q: str) -> frozenset[str]:
    nums: set[str] = set()
    for m in NUM_RE.finditer(q):
        raw = m.group(1).replace(",", "")
        try:
            fv = float(raw)
            norm = str(int(fv)) if fv.is_integer() else f"{fv:g}"
        except ValueError:
            norm = raw
        nums.add(norm)
    return frozenset(nums)


def extract_quoted(q: str) -> tuple[str, ...]:
    out = []
    for m in QUOTED_RE.finditer(q):
        val = (m.group(1) or m.group(2) or "").strip()
        if val:
            out.append(val.lower())
    return tuple(sorted(set(out)))


def extract_cap_entities(q: str) -> frozenset[str]:
    """Extract mid-sentence capitalized named-entity spans (domain-agnostic)."""
    # Strip quoted strings first (already checked by quoted literals)
    q_noq = QUOTED_RE.sub(" ", q)
    # Remove sentence-start words after start / ? / . / !
    spans: set[str] = set()
    # Tokenize keeping word position
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9'\-]*|[.?!;:]", q_noq)
    at_start = True
    cur: list[str] = []
    for tok in tokens:
        if tok in ".?!;:":
            if cur:
                spans.add(" ".join(cur).lower())
                cur = []
            at_start = True
            continue
        is_cap = tok[0].isupper() and not tok.isupper()
        is_allcap_entity = tok.isupper() and len(tok) >= 2 and tok not in CAP_IGNORE
        if (is_cap or is_allcap_entity) and not at_start and tok not in CAP_IGNORE:
            # Skip possessive trailing 's
            clean = re.sub(r"'s$", "", tok)
            if clean and clean not in CAP_IGNORE:
                cur.append(clean)
        else:
            if cur:
                spans.add(" ".join(cur).lower())
                cur = []
        at_start = False
    if cur:
        spans.add(" ".join(cur).lower())
    # Filter trivial single-word generic tokens
    return frozenset(s for s in spans if len(s) >= 2 and s not in STOP_WORDS)


def match_schema_terms(norm_text: str, terms: list[str]) -> frozenset[str]:
    """Greedy phrase match of public schema terms in singularized question text."""
    matched: set[str] = set()
    padded = f" {norm_text} "
    # Prevent double counting shorter substrings already covered by a longer match
    covered = [False] * len(padded)
    for term in terms:
        needle = f" {term} "
        start = 0
        while True:
            pos = padded.find(needle, start)
            if pos == -1:
                break
            end = pos + len(needle)
            if not any(covered[pos + 1 : end - 1]):
                matched.add(term)
                for k in range(pos + 1, end - 1):
                    covered[k] = True
            start = pos + 1
    return frozenset(matched)


def extract_features(question: str, db_id: str, schema_index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    q_clean = re.sub(r"\s+", " ", question.strip())
    q_low = q_clean.lower()
    # Normalized singularized word sequence for schema matching
    raw_words = re.findall(r"[a-z0-9]+", q_low)
    norm_text = " ".join(singularize(w) for w in raw_words)
    word_set = set(raw_words) | set(norm_text.split())

    sch = schema_index.get(db_id, {"attr_terms": [], "table_terms": []})
    return {
        "q_low": q_low,
        "modes": extract_query_modes(q_low),
        "numbers": extract_numbers(q_clean),
        "top_k": frozenset(ORDINAL_TOP_RE.findall(q_low)),
        "quoted": extract_quoted(q_clean),
        "has_neg": bool(NEG_RE.search(q_low)),
        "has_group": bool(GROUP_RE.search(q_low)),
        "has_distinct": bool(DISTINCT_RE.search(q_low)),
        "word_set": word_set,
        "cap_entities": extract_cap_entities(q_clean),
        "schema_attrs": match_schema_terms(norm_text, sch["attr_terms"]),
        "schema_tables": match_schema_terms(norm_text, sch["table_terms"]),
    }


def check_param_conflict(f1: dict[str, Any], f2: dict[str, Any]) -> str | None:
    """Return conflict reason if structured key parameters disagree, else None."""
    if f1["modes"] != f2["modes"]:
        return "query_mode"
    if f1["numbers"] != f2["numbers"] or f1["top_k"] != f2["top_k"]:
        return "numeric_param"
    # Quoted literals: conflict only if a quoted literal from one question does not appear in the other
    for lit in f1["quoted"]:
        if lit not in f2["q_low"]:
            return "quoted_literal"
    for lit in f2["quoted"]:
        if lit not in f1["q_low"]:
            return "quoted_literal"
    if f1["has_neg"] != f2["has_neg"] or f1["has_group"] != f2["has_group"]:
        return "polarity_group"
    if f1["has_distinct"] != f2["has_distinct"]:
        return "distinct_flag"
    # Direction / antonym pairs
    w1, w2 = f1["word_set"], f2["word_set"]
    for pos_set, neg_set in DIRECTION_PAIRS:
        if (w1 & pos_set and w2 & neg_set and not (w1 & neg_set) and not (w2 & pos_set)) or (
            w1 & neg_set and w2 & pos_set and not (w1 & pos_set) and not (w2 & neg_set)
        ):
            return "polarity_group"
    return None


def check_schema_entity_conflict(f1: dict[str, Any], f2: dict[str, Any]) -> str | None:
    """Return conflict reason if named entities or public schema attributes/tables disagree."""
    for ent in f1["cap_entities"]:
        if ent not in f2["q_low"]:
            return "named_entity"
    for ent in f2["cap_entities"]:
        if ent not in f1["q_low"]:
            return "named_entity"
    if f1["schema_attrs"] != f2["schema_attrs"]:
        return "schema_attr"
    if f1["schema_tables"] != f2["schema_tables"]:
        return "schema_table"
    return None


def decide_pair(strategy: str, sim: float, thr: float, f1: dict[str, Any], f2: dict[str, Any]) -> tuple[bool, str]:
    """PURE online decision function. Never sees SQL, evidence, or execution results."""
    if sim < thr:
        return False, "below_sim"
    if strategy == "sim_only":
        return True, "admit"
    r_param = check_param_conflict(f1, f2)
    if r_param is not None:
        return False, r_param
    if strategy == "sim_param":
        return True, "admit"
    if strategy == "sim_param_schema":
        r_sch = check_schema_entity_conflict(f1, f2)
        if r_sch is not None:
            return False, r_sch
        return True, "admit"
    raise ValueError(f"Unknown strategy: {strategy}")


# ---------------------------------------------------------------------------
# Metrics helpers
# ---------------------------------------------------------------------------


def summarize_decisions(records: list[tuple[bool, str, str]]) -> dict[str, Any]:
    """records: list of (admitted, reason, gt_class)."""
    total_all = len(records)
    gt_counts = Counter(c for _, _, c in records)
    dec = [(adm, rsn, c) for adm, rsn, c in records if is_decidable(c)]
    n_dec = len(dec)
    n_conflict = sum(1 for _, _, c in dec if c == "conflict")
    n_match = sum(1 for _, _, c in dec if is_match(c))
    n_match_nd = sum(1 for _, _, c in dec if c == "match_nondegenerate")
    n_match_deg = n_match - n_match_nd

    admitted = [(adm, rsn, c) for adm, rsn, c in dec if adm]
    a_cnt = len(admitted)
    w_cnt = sum(1 for _, _, c in admitted if c == "conflict")
    c_cnt = sum(1 for _, _, c in admitted if is_match(c))
    c_nd = sum(1 for _, _, c in admitted if c == "match_nondegenerate")
    c_deg = c_cnt - c_nd

    rej_reasons = Counter(rsn for adm, rsn, _ in dec if not adm)
    return {
        "N_all": total_all,
        "N_dec": n_dec,
        "excluded": {
            "unexec": gt_counts["unexec"],
            "truncated": gt_counts["truncated"],
            "nondet_limit": gt_counts["nondet_limit"],
        },
        "gt_conflict": n_conflict,
        "gt_match": n_match,
        "gt_match_nondeg": n_match_nd,
        "gt_match_deg": n_match_deg,
        "A": a_cnt,
        "A_over_N": round(a_cnt / n_dec, 6) if n_dec else None,
        "C": c_cnt,
        "C_nondeg": c_nd,
        "C_deg": c_deg,
        "C_over_N": round(c_cnt / n_dec, 6) if n_dec else None,
        "W": w_cnt,
        "W_over_N": round(w_cnt / n_dec, 6) if n_dec else None,
        "W_over_A": round(w_cnt / a_cnt, 6) if a_cnt else None,
        "conflict_interception_rate": round((n_conflict - w_cnt) / n_conflict, 6) if n_conflict else None,
        "false_rejection_rate": round((n_match - c_cnt) / n_match, 6) if n_match else None,
        "nondeg_false_rejection_rate": round((n_match_nd - c_nd) / n_match_nd, 6) if n_match_nd else None,
        "reject_reasons": dict(sorted(rej_reasons.items())),
    }


def collect_static_pairs(
    dev: list[dict[str, Any]],
    embs: np.ndarray,
    by_db: dict[str, list[int]],
    db_subset: frozenset[str],
    thr: float,
) -> list[tuple[int, int, float]]:
    pairs: list[tuple[int, int, float]] = []
    for db_id in sorted(db_subset):
        idxs = by_db[db_id]
        sub = embs[idxs]
        sim = sub @ sub.T
        n = len(idxs)
        for i in range(n):
            for j in range(i + 1, n):
                s = float(sim[i, j])
                if s >= thr:
                    pairs.append((idxs[i], idxs[j], s))
    return pairs


def collect_seq_top1_candidates(
    embs: np.ndarray,
    by_db: dict[str, list[int]],
    db_subset: frozenset[str],
    base_thr: float,
    n_seeds: int = SEQ_SEEDS,
    base_seed: int = SEQ_BASE_SEED,
) -> list[list[tuple[int, int, float]]]:
    """Generate 20 fixed-seed sequential top-1 candidate streams with sim >= base_thr."""
    rng = np.random.default_rng(base_seed)
    all_seeds: list[list[tuple[int, int, float]]] = []
    for _ in range(n_seeds):
        stream: list[tuple[int, int, float]] = []
        for db_id in sorted(db_subset):
            idxs = by_db[db_id]
            perm = rng.permutation(idxs)
            sub = embs[perm]
            sim = sub @ sub.T
            for pos in range(1, len(perm)):
                best_prev = int(np.argmax(sim[pos, :pos]))
                best_sim = float(sim[pos, best_prev])
                if best_sim >= base_thr:
                    stream.append((int(perm[pos]), int(perm[best_prev]), best_sim))
        all_seeds.append(stream)
    return all_seeds


def eval_seq_strategy(
    streams: list[list[tuple[int, int, float]]],
    strategy: str,
    thr: float,
    features: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    per_seed = []
    agg_reasons = Counter()
    for stream in streams:
        recs = []
        for gi, gj, s in stream:
            adm, rsn = decide_pair(strategy, s, thr, features[gi], features[gj])
            gt = classify_pair(results[gi], results[gj])
            recs.append((adm, rsn, gt))
            if is_decidable(gt) and not adm:
                agg_reasons[rsn] += 1
        per_seed.append(summarize_decisions(recs))

    def ms(key: str) -> dict[str, float | None]:
        vals = [d[key] for d in per_seed if d[key] is not None]
        if not vals:
            return {"mean": None, "std": None}
        return {"mean": round(float(np.mean(vals)), 6), "std": round(float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0, 6)}

    return {
        "n_seeds": len(streams),
        "threshold": round(thr, 4),
        "N_dec": ms("N_dec"),
        "A": ms("A"),
        "A_over_N": ms("A_over_N"),
        "C": ms("C"),
        "C_nondeg": ms("C_nondeg"),
        "C_deg": ms("C_deg"),
        "C_over_N": ms("C_over_N"),
        "W": ms("W"),
        "W_over_N": ms("W_over_N"),
        "W_over_A": ms("W_over_A"),
        "conflict_interception_rate": ms("conflict_interception_rate"),
        "false_rejection_rate": ms("false_rejection_rate"),
        "nondeg_false_rejection_rate": ms("nondeg_false_rejection_rate"),
        "gt_conflict": ms("gt_conflict"),
        "gt_match": ms("gt_match"),
        "gt_match_nondeg": ms("gt_match_nondeg"),
        "gt_match_deg": ms("gt_match_deg"),
        "total_reject_reasons_20seeds": dict(sorted(agg_reasons.items())),
    }


def find_equal_rate_threshold_static(
    pairs: list[tuple[int, int, float]],
    target_rate: float,
    features: list[dict[str, Any]],
    results: list[dict[str, Any]],
    base_thr: float,
) -> float:
    """Find sim_only threshold in [base_thr, 1.0] whose decidable A/N is closest to target_rate."""
    dec_sims = sorted(s for gi, gj, s in pairs if is_decidable(classify_pair(results[gi], results[gj])))
    if not dec_sims:
        return 1.0
    n = len(dec_sims)
    best_thr = base_thr
    best_diff = 1e9
    for k in range(int(round(base_thr * 1000)), 1001):
        t = k / 1000.0
        # number with sim >= t
        adm = sum(1 for s in dec_sims if s >= t)
        rate = adm / n
        diff = abs(rate - target_rate)
        if diff < best_diff - 1e-12:
            best_diff = diff
            best_thr = t
    return best_thr


def find_equal_rate_threshold_seq(
    streams: list[list[tuple[int, int, float]]],
    target_rate: float,
    results: list[dict[str, Any]],
    base_thr: float,
) -> float:
    dec_sims_per_seed = [
        [s for gi, gj, s in st if is_decidable(classify_pair(results[gi], results[gj]))]
        for st in streams
    ]
    best_thr = base_thr
    best_diff = 1e9
    for k in range(int(round(base_thr * 1000)), 1001):
        t = k / 1000.0
        rates = [sum(1 for s in ds if s >= t) / len(ds) for ds in dec_sims_per_seed if ds]
        mean_rate = float(np.mean(rates)) if rates else 0.0
        diff = abs(mean_rate - target_rate)
        if diff < best_diff - 1e-12:
            best_diff = diff
            best_thr = t
    return best_thr


def run_label_permutation_invariance_test(
    dev: list[dict[str, Any]],
    embs: np.ndarray,
    tables_json: list[dict[str, Any]],
    by_db: dict[str, list[int]],
) -> dict[str, Any]:
    """Executable zero-leakage test: shuffle/blank SQL, evidence, difficulty & verify 100% identical online decisions."""
    schema_idx = build_schema_index(tables_json)
    feats_clean = [extract_features(r["question"], r["db_id"], schema_idx) for r in dev]

    # Build a label-shuffled and blanked copy
    rng = random.Random(42)
    shuffled_sql = [r["SQL"] for r in dev]
    rng.shuffle(shuffled_sql)
    dev_corrupt = []
    for idx, r in enumerate(dev):
        dev_corrupt.append(
            {
                "question_id": r["question_id"],
                "db_id": r["db_id"],
                "question": r["question"],
                "SQL": shuffled_sql[idx] if idx % 2 == 0 else "",
                "evidence": "" if idx % 2 == 0 else "CORRUPTED_EVIDENCE_NO_EFFECT",
                "difficulty": "shuffled",
            }
        )
    feats_corrupt = [extract_features(r["question"], r["db_id"], schema_idx) for r in dev_corrupt]

    pairs = collect_static_pairs(dev, embs, by_db, DEV_DBS | EVAL_DBS, 0.80)
    checked = 0
    mismatches = 0
    for strategy in ("sim_only", "sim_param", "sim_param_schema"):
        for gi, gj, s in pairs:
            d1 = decide_pair(strategy, s, 0.80, feats_clean[gi], feats_clean[gj])
            d2 = decide_pair(strategy, s, 0.80, feats_corrupt[gi], feats_corrupt[gj])
            checked += 1
            if d1 != d2:
                mismatches += 1
    assert mismatches == 0, f"Label-permutation leakage detected: {mismatches} mismatches!"
    return {
        "passed": True,
        "pairs_checked_per_strategy": len(pairs),
        "total_decisions_checked": checked,
        "mismatches": mismatches,
    }


def extract_conflict_examples(
    pairs: list[tuple[int, int, float]],
    dev: list[dict[str, Any]],
    features: list[dict[str, Any]],
    results: list[dict[str, Any]],
    max_examples: int = 3,
) -> list[dict[str, Any]]:
    """Pick clean, diverse real held-out conflict examples intercepted by sim_param_schema."""
    candidates = []
    for gi, gj, s in sorted(pairs, key=lambda x: -x[2]):
        gt = classify_pair(results[gi], results[gj])
        if gt != "conflict":
            continue
        adm_only, _ = decide_pair("sim_only", s, PRIMARY_THR, features[gi], features[gj])
        adm_full, rsn_full = decide_pair("sim_param_schema", s, PRIMARY_THR, features[gi], features[gj])
        if adm_only and not adm_full and s >= 0.88:
            r1, r2 = results[gi], results[gj]
            candidates.append(
                {
                    "db_id": dev[gi]["db_id"],
                    "sim": round(s, 4),
                    "reject_reason": rsn_full,
                    "q1": dev[gi]["question"],
                    "q2": dev[gj]["question"],
                    "nrows1": r1["nrows"],
                    "ncols1": r1["ncols"],
                    "preview1": r1["preview"],
                    "nrows2": r2["nrows"],
                    "ncols2": r2["ncols"],
                    "preview2": r2["preview"],
                    "question_id_1": dev[gi]["question_id"],
                    "question_id_2": dev[gj]["question_id"],
                }
            )
    # Pick distinct DBs and distinct rejection reasons where possible
    chosen: list[dict[str, Any]] = []
    used_dbs: set[str] = set()
    used_rsns: set[str] = set()
    for c in candidates:
        if len(chosen) >= max_examples:
            break
        if c["db_id"] not in used_dbs and c["reject_reason"] not in used_rsns:
            chosen.append(c)
            used_dbs.add(c["db_id"])
            used_rsns.add(c["reject_reason"])
    for c in candidates:
        if len(chosen) >= max_examples:
            break
        if c not in chosen and c["db_id"] not in used_dbs:
            chosen.append(c)
            used_dbs.add(c["db_id"])
    return chosen


def main() -> None:
    t_start = time.monotonic()
    dev = json.loads((DEV_ROOT / "dev.json").read_text(encoding="utf-8"))
    tables_json = json.loads((DEV_ROOT / "dev_tables.json").read_text(encoding="utf-8"))
    embs = np.load(EMB_PATH)["embeddings"].astype(np.float32)
    assert embs.shape[0] == len(dev), f"Embedding count mismatch: {embs.shape[0]} vs {len(dev)}"

    # Execute gold SQLs read-only (OFFLINE ONLY)
    db_root = DEV_ROOT / "dev_databases"
    conns: dict[str, sqlite3.Connection] = {}
    results: list[dict[str, Any]] = []
    by_db: dict[str, list[int]] = defaultdict(list)
    for idx, r in enumerate(dev):
        db_id = r["db_id"]
        by_db[db_id].append(idx)
        if db_id not in conns:
            p = db_root / db_id / f"{db_id}.sqlite"
            conns[db_id] = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        results.append(exec_sql_signature(conns[db_id], r["SQL"], timeout_s=5.0))
    for c in conns.values():
        c.close()

    # Verify clean DB split partition
    all_dbs = frozenset(by_db.keys())
    assert DEV_DBS.isdisjoint(EVAL_DBS)
    assert DEV_DBS | EVAL_DBS == all_dbs

    # Build public-schema index & extract ONLINE features (no SQL/evidence/results passed)
    schema_index = build_schema_index(tables_json)
    features = [extract_features(r["question"], r["db_id"], schema_index) for r in dev]

    # 1. Executable label-permutation invariance test
    leak_test = run_label_permutation_invariance_test(dev, embs, tables_json, by_db)
    print(f"Label-permutation invariance test: PASSED ({leak_test['total_decisions_checked']} decisions checked)")

    # 2. Static same-DB diagnosis across thresholds (dev, eval, all)
    static_results: dict[str, Any] = {}
    for split_name, db_set in (("rule_dev_4dbs", DEV_DBS), ("held_out_eval_7dbs", EVAL_DBS), ("all_11dbs", all_dbs)):
        split_out: dict[str, Any] = {}
        for thr in STATIC_THRESHOLDS:
            pairs = collect_static_pairs(dev, embs, by_db, db_set, thr)
            entry = {}
            for strategy in ("sim_only", "sim_param", "sim_param_schema"):
                recs = []
                for gi, gj, s in pairs:
                    adm, rsn = decide_pair(strategy, s, thr, features[gi], features[gj])
                    recs.append((adm, rsn, classify_pair(results[gi], results[gj])))
                entry[strategy] = summarize_decisions(recs)
            split_out[f"{thr:.2f}"] = entry
        static_results[split_name] = split_out

    # 3. 20-seed sequential top-1 historical retrieval (PRIMARY comparison at 0.85, secondary at 0.88)
    seq_results: dict[str, Any] = {}
    eq_thresholds: dict[str, Any] = {}
    for thr in (PRIMARY_THR, SECONDARY_THR):
        thr_key = f"{thr:.2f}"
        streams_dev = collect_seq_top1_candidates(embs, by_db, DEV_DBS, thr)
        streams_eval = collect_seq_top1_candidates(embs, by_db, EVAL_DBS, thr)
        streams_all = collect_seq_top1_candidates(embs, by_db, all_dbs, thr)

        # Match equal-admission-rate threshold on DEV DBs (frozen before held-out eval)
        dev_full = eval_seq_strategy(streams_dev, "sim_param_schema", thr, features, results)
        target_dev_rate = dev_full["A_over_N"]["mean"] or 0.0
        thr_eq_dev = find_equal_rate_threshold_seq(streams_dev, target_dev_rate, results, thr)

        # Also compute ex-post matched threshold on held-out 7 DBs purely for risk-coverage curve reference
        eval_full = eval_seq_strategy(streams_eval, "sim_param_schema", thr, features, results)
        target_eval_rate = eval_full["A_over_N"]["mean"] or 0.0
        thr_eq_eval_expost = find_equal_rate_threshold_seq(streams_eval, target_eval_rate, results, thr)

        eq_thresholds[thr_key] = {
            "dev_target_A_over_N": target_dev_rate,
            "thr_eq_frozen_from_dev": round(thr_eq_dev, 3),
            "eval_target_A_over_N_expost": target_eval_rate,
            "thr_eq_expost_ref": round(thr_eq_eval_expost, 3),
        }

        seq_results[thr_key] = {
            "rule_dev_4dbs": {
                "sim_only": eval_seq_strategy(streams_dev, "sim_only", thr, features, results),
                "sim_param": eval_seq_strategy(streams_dev, "sim_param", thr, features, results),
                "sim_param_schema": dev_full,
                "sim_equal_rate_dev": eval_seq_strategy(streams_dev, "sim_only", thr_eq_dev, features, results),
            },
            "held_out_eval_7dbs": {
                "sim_only": eval_seq_strategy(streams_eval, "sim_only", thr, features, results),
                "sim_param": eval_seq_strategy(streams_eval, "sim_param", thr, features, results),
                "sim_param_schema": eval_full,
                "sim_equal_rate_frozen_dev": eval_seq_strategy(streams_eval, "sim_only", thr_eq_dev, features, results),
                "sim_equal_rate_expost_ref": eval_seq_strategy(streams_eval, "sim_only", thr_eq_eval_expost, features, results),
            },
            "all_11dbs": {
                "sim_only": eval_seq_strategy(streams_all, "sim_only", thr, features, results),
                "sim_param": eval_seq_strategy(streams_all, "sim_param", thr, features, results),
                "sim_param_schema": eval_seq_strategy(streams_all, "sim_param_schema", thr, features, results),
                "sim_equal_rate_frozen_dev": eval_seq_strategy(streams_all, "sim_only", thr_eq_dev, features, results),
            },
        }

    # 4. Risk-coverage curve for sim_only on held-out 7 DBs (sequential top-1 base 0.85, sweep 0.85..0.99)
    streams_eval_085 = collect_seq_top1_candidates(embs, by_db, EVAL_DBS, 0.85)
    rc_curve_eval = []
    for k in range(85, 100):
        t = k / 100.0
        st = eval_seq_strategy(streams_eval_085, "sim_only", t, features, results)
        rc_curve_eval.append(
            {
                "thr": round(t, 2),
                "A_over_N": st["A_over_N"]["mean"],
                "C_over_N": st["C_over_N"]["mean"],
                "W_over_N": st["W_over_N"]["mean"],
                "W_over_A": st["W_over_A"]["mean"],
            }
        )

    # Also static equal-rate check on held-out 7 DBs @ 0.85
    eval_pairs_085 = collect_static_pairs(dev, embs, by_db, EVAL_DBS, PRIMARY_THR)
    eval_static_full_085 = static_results["held_out_eval_7dbs"]["0.85"]["sim_param_schema"]
    thr_eq_static_eval = find_equal_rate_threshold_static(
        eval_pairs_085, eval_static_full_085["A_over_N"] or 0.0, features, results, PRIMARY_THR
    )
    recs_eq_static = [
        (*decide_pair("sim_only", s, thr_eq_static_eval, features[gi], features[gj]), classify_pair(results[gi], results[gj]))
        for gi, gj, s in eval_pairs_085
    ]
    static_eq_eval_085 = {
        "thr_eq_expost_ref": round(thr_eq_static_eval, 3),
        "metrics": summarize_decisions(recs_eq_static),
    }

    # 5. Extract 3 real verified conflict examples from held-out 7 DBs @ >=0.88
    examples = extract_conflict_examples(eval_pairs_085, dev, features, results, max_examples=3)

    report = {
        "meta": {
            "dataset": "BIRD dev (dev_20240627, 1,534 Qs, 11 SQLite DBs)",
            "embedding_model": "Xenova/bge-small-en-v1.5 (ONNX, CLS pool, L2 normalized)",
            "db_split": {
                "rule_dev_4dbs": sorted(DEV_DBS),
                "rule_dev_questions": sum(len(by_db[d]) for d in DEV_DBS),
                "held_out_eval_7dbs": sorted(EVAL_DBS),
                "held_out_eval_questions": sum(len(by_db[d]) for d in EVAL_DBS),
            },
            "seq_seeds": SEQ_SEEDS,
            "seq_base_seed": SEQ_BASE_SEED,
            "primary_threshold": PRIMARY_THR,
            "secondary_threshold": SECONDARY_THR,
            "runtime_s": round(time.monotonic() - t_start, 2),
        },
        "label_permutation_invariance_test": leak_test,
        "equal_rate_thresholds": eq_thresholds,
        "sequential_top1_20seeds": seq_results,
        "static_pairs": static_results,
        "static_held_out_085_equal_rate_expost_ref": static_eq_eval_085,
        "risk_coverage_curve_eval_seq085_sim_only": rc_curve_eval,
        "held_out_conflict_examples": examples,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / "eval_report.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"SAVED -> {out_path} ({report['meta']['runtime_s']}s)")

    # Concise console summary
    print("\n=== HELD-OUT 7 DBs: 20-SEED SEQUENTIAL TOP-1 (thr=0.85, PRIMARY) ===")
    for name, d in seq_results["0.85"]["held_out_eval_7dbs"].items():
        print(
            f"  {name:26s} | N={d['N_dec']['mean']:6.2f} | A/N={d['A_over_N']['mean']*100:5.2f}% "
            f"| C/N={d['C_over_N']['mean']*100:5.2f}% (deg={d['C_deg']['mean']:.2f}) "
            f"| W/N={d['W_over_N']['mean']*100:5.2f}% | W/A={(d['W_over_A']['mean']*100 if d['W_over_A']['mean'] is not None else float('nan')):5.2f}% "
            f"| Interc={d['conflict_interception_rate']['mean']*100:5.2f}% | FRR={(d['false_rejection_rate']['mean']*100 if d['false_rejection_rate']['mean'] is not None else float('nan')):5.2f}%"
        )

    print("\n=== HELD-OUT 7 DBs: 20-SEED SEQUENTIAL TOP-1 (thr=0.88, SECONDARY) ===")
    for name, d in seq_results["0.88"]["held_out_eval_7dbs"].items():
        print(
            f"  {name:26s} | N={d['N_dec']['mean']:6.2f} | A/N={d['A_over_N']['mean']*100:5.2f}% "
            f"| C/N={d['C_over_N']['mean']*100:5.2f}% (deg={d['C_deg']['mean']:.2f}) "
            f"| W/N={d['W_over_N']['mean']*100:5.2f}% | W/A={(d['W_over_A']['mean']*100 if d['W_over_A']['mean'] is not None else float('nan')):5.2f}% "
            f"| Interc={d['conflict_interception_rate']['mean']*100:5.2f}% | FRR={(d['false_rejection_rate']['mean']*100 if d['false_rejection_rate']['mean'] is not None else float('nan')):5.2f}%"
        )

    print("\n=== HELD-OUT CONFLICT EXAMPLES ===")
    for i, ex in enumerate(examples, 1):
        print(f"  [{i}] db={ex['db_id']} sim={ex['sim']} reason={ex['reject_reason']}")
        print(f"      Q1: {ex['q1']}  -> rows={ex['nrows1']}, cols={ex['ncols1']}, prev={ex['preview1']}")
        print(f"      Q2: {ex['q2']}  -> rows={ex['nrows2']}, cols={ex['ncols2']}, prev={ex['preview2']}")


if __name__ == "__main__":
    main()
