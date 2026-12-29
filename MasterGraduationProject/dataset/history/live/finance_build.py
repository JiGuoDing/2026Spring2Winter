"""Offline manifest builder. Run python -B -m live.finance_build from dataset/history."""
from __future__ import annotations

import csv
from datetime import date
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from expanded.sec import Backend, OPENING, PORTFOLIOS, _check, _json_cell

HISTORY = Path(__file__).resolve().parents[1]
OUTPUT = HISTORY / "results/live_sources"
AUDIT = HISTORY.parents[1] / "design/research/public_data_audit_20261224"
INVENTORY = "cf8d725d8cafbfc7e1db576721b67c05d7a3e69ba3b7db3c5f291f98dfef9a28"
ENGLISH = {
    "all": "all tracked companies",
    "december": "companies with December year-ends",
    "off_cycle": "companies with non-December year-ends",
    "february_release": "companies whose latest report at opening became readable in February",
    "early_release": "companies whose latest report at opening became readable within 50 days of year-end",
    "awaiting_update": "companies whose latest report at opening ended before 2024",
}


def manifest(db):
    groups = dict(db.rosters)
    labels, en = dict(PORTFOLIOS), dict(ENGLISH)
    kinds = dict.fromkeys(groups, "group")
    docs = sorted(db.evidence, key=lambda row: row["symbol"])
    _check(len({row["symbol"] for row in docs}) == len(docs), "nonunique opening symbol")
    for row in docs:
        symbol = row["symbol"]
        key = "company_" + symbol.lower()
        groups[key] = [row["cik"]]
        labels[key] = f"股票代码为 {symbol} 的公司"
        en[key] = f"the company with ticker {symbol}"
        kinds[key] = "company"
    pairs = {}
    for a, b in combinations(docs, 2):
        delta = abs((date.fromisoformat(a["ready"][:10]) - date.fromisoformat(b["ready"][:10])).days)
        if a["period"] != b["period"] or delta > 2:
            continue
        x, y = a["symbol"], b["symbol"]
        key = f"pair_{x}_{y}".lower()
        groups[key] = sorted([a["cik"], b["cik"]])
        labels[key] = f"股票代码为 {x} 和 {y} 的两家公司"
        en[key] = f"the two companies with tickers {x} and {y}"
        kinds[key] = "pair"
        pairs[key] = dict(opening_period=a["period"], ready_gap_days=delta)
    _check(len(set(map(tuple, groups.values()))) == len(groups), "duplicate company scope")
    # Metadata for the selected documents only. No future amendment, value,
    # question count or execution outcome participates in group construction.
    info = {acc: dict(source_url=origin, source_sha256=h, received=_json_cell(received))
            for acc, origin, h, received in db.db.execute(
                "SELECT accession,origin,sha256,received FROM filing WHERE ready<=?", [OPENING]).fetchall()}
    evidence = [dict(r, **info[r["accession"]]) for r in db.evidence]
    return dict(freeze=_json_cell(OPENING), source=db.source_sha256, groups=groups,
                labels=labels, labels_en=en, kind=kinds, evidence=evidence, pairs=pairs,
                criterion="At opening, same latest annual period end and at most two UTC calendar days "
                          "between replay-ready dates. These pairs are not industry peers.",
                sql=db.sql_hashes, scoped_sql=db.scoped_hashes)


def candidates(covered):
    """Only a CIK inventory. It is never loaded by the replay backend."""
    blob = (AUDIT / "finance_inventory.csv").read_bytes()
    _check(sha256(blob).hexdigest() == INVENTORY, "FinDER inventory")
    records = list(csv.DictReader(blob.decode("utf-8-sig").splitlines()))
    indexes = {r["cik"]: r["file"] for r in records}
    _check(len(records) == len(indexes) == 497 and set(covered) <= indexes.keys(), "CIK inventory")
    return dict(source="Linq-AI-Research/FinDER, 10-k.zip",
                revision="https://huggingface.co/datasets/Linq-AI-Research/FinDER/tree/"
                         "c4c1b6454aef7f0bb1c37235c7f52ce644642da0",
                license_as_recorded="CC BY-NC 4.0, from the prior local dataset-card review",
                inventory="design/research/public_data_audit_20261224/finance_inventory.csv",
                inventory_sha256=INVENTORY, archive_ciks=len(indexes), already_replayed=len(covered),
                missing="Match each report to its accession, acceptance time, original, revision history "
                        "and context-checked facts before use. Archive filenames are not as-of tickers.",
                excluded_from_replay=[dict(cik=k, archive_file=indexes[k] + ".html")
                                      for k in sorted(indexes.keys() - set(covered))])


def issue(path, data):
    blob = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
    if path.exists():
        _check(path.read_bytes() == blob, "different existing manifest " + str(path))
    else:
        with path.open("xb") as f:
            f.write(blob)
    print(path.name, sha256(blob).hexdigest())


def build():
    db = Backend()
    try:
        report = manifest(db)
        backlog = candidates(report["groups"]["all"])
        OUTPUT.mkdir(exist_ok=True, parents=True)
        issue(OUTPUT / "finance.json", report)
        issue(OUTPUT / "finance_candidates.json", backlog)
    finally:
        db.close()


if __name__ == "__main__":
    build()
