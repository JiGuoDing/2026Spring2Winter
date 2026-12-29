"""Read-only, strict XML/XPath cross-check of the pinned financial source files.

No filing facts are exported. The only output is an append-only JSON receipt.
"""
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[4]
AUDIT = PROJECT / "design/research/public_data_audit_20261224"
sys.path.insert(0, str(AUDIT / ".deps"))
from lxml import etree

CSV = PROJECT / "dataset/unified_timeline/results/finance.csv"
OUTPUT = PROJECT / "dataset/history/results/filing_source_audit.json"
TAGS = ("us-gaap:Assets", "us-gaap:Liabilities", "us-gaap:AssetsCurrent",
        "us-gaap:LiabilitiesCurrent")
NS = {"x": "http://www.xbrl.org/2003/instance", "i": "http://www.xbrl.org/2013/inlineXBRL"}
XSI = "{http://www.w3.org/2001/XMLSchema-instance}nil"
CONTEXTS = etree.XPath(
    "//x:context[count(*)=2 and count(x:entity/*)=1 and count(x:period/*)=1 "
    "and count(x:entity/x:identifier[@scheme='http://www.sec.gov/CIK'])=1 "
    "and normalize-space(x:period/x:instant)=$period]", namespaces=NS)
USD = etree.XPath("//x:unit[count(*)=1 and normalize-space(x:measure)='iso4217:USD']",
                  namespaces=NS)
FACTS = etree.XPath("//i:nonFraction[" + " or ".join(f"@name='{tag}'" for tag in TAGS)
                    + "]", namespaces=NS)


def sha(content):
    return hashlib.sha256(content).hexdigest()


def digest(rows):
    return sha(json.dumps(sorted(rows), separators=(",", ":")).encode())


def amount(el):
    """Use exact rationals for decimal strings. No rounding of fractional dollars."""
    if len(el) or el.get(XSI, "false") not in ("false", "0") or el.get("continuedAt"):
        return None
    text = (el.text or "").strip()
    scale = el.get("scale", "0")
    fmt = el.get("format")
    if fmt and not el.nsmap.get("ixt", "").startswith("http://www.xbrl.org/inlineXBRL/transformation/"):
        return None
    if not re.fullmatch(r"[+-]?[0-9]{1,2}", scale) or el.get("sign") not in (None, "-"):
        return None
    if fmt == "ixt:fixed-zero":
        return 0
    if fmt not in (None, "ixt:num-dot-decimal", "ixt:numdotdecimal"):
        return None
    if not re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?", text):
        return None
    if "," in text and not fmt:
        return None
    value = Fraction(text.replace(",", "")) * Fraction(10)**int(scale)
    if value.denominator != 1:
        return None
    return -value.numerator if el.get("sign") else value.numerator


def inspect(row, data, selected, reasons, diagnostics):
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False,
                             recover=False, remove_comments=True)
    try:
        doc = etree.fromstring(data, parser)
    except etree.XMLSyntaxError:
        for tag in TAGS:
            reasons[tag]["invalid_xml"] += 1
        return
    diagnostics["strict_xml_documents"] += 1
    contexts = set()
    for ctx in CONTEXTS(doc, period=row["period"]):
        cik = ctx.xpath("normalize-space(x:entity/x:identifier)", namespaces=NS)
        if re.fullmatch("[0-9]+", cik) and int(cik) == int(row["cik"]):
            contexts.add(ctx.get("id"))
    units = {u.get("id") for u in USD(doc)
             if u[0].nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217"}
    values = defaultdict(list)
    seen = set()
    in_scope = set()
    for el in FACTS(doc):
        tag = el.get("name")
        seen.add(tag)
        if not el.get("contextRef") or el.get("contextRef") not in contexts:
            diagnostics["other_context_facts"] += 1
            continue
        in_scope.add(tag)
        if not el.get("unitRef") or el.get("unitRef") not in units:
            diagnostics["other_unit_facts"] += 1
            continue
        valid_ns = re.fullmatch("http://fasb.org/us-gaap/[0-9]{4}", el.nsmap.get("us-gaap", ""))
        values[tag].append(amount(el) if valid_ns else None)
    for tag in TAGS:
        found = values[tag]
        if tag not in seen:
            status = "no_tag"
        elif tag not in in_scope:
            status = "no_matching_context"
        elif not found:
            status = "no_usd_fact"
        elif None in found:
            status = "unparsed_or_noninteger"
        elif len(set(found)) != 1:
            status = "conflict"
        else:
            selected.append((row["accession"], tag, found[0]))
            status = "known"
            diagnostics["duplicate_agreeing_facts"] += len(found)-1
        reasons[tag][status] += 1


def main():
    with CSV.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    if not rows or len({r["accession"] for r in rows}) != len(rows):
        raise ValueError("Missing or duplicate source keys")
    reasons = {tag: Counter() for tag in TAGS}
    diagnostics = Counter()
    selected = []
    for row in rows:
        accession = row["accession"]
        if not re.fullmatch("[0-9]{10}-[0-9]{2}-[0-9]{6}", accession):
            raise ValueError("Unexpected accession")
        data = (AUDIT / "raw" / (accession + ".html")).read_bytes()
        if len(data) != int(row["bytes"]) or sha(data) != row["sha256"]:
            raise ValueError("Source length or SHA-256 mismatch")
        inspect(row, data, selected, reasons, diagnostics)
    result = dict(scope="historical source cross-check only", source_files=len(rows),
                  verified_sha256=len(rows), manifest_sha256=sha(CSV.read_bytes()),
                  script_sha256=sha(Path(__file__).read_bytes()), diagnostics=diagnostics,
                  counts=reasons, known=len(selected), unknown=len(rows)*len(TAGS)-len(selected),
                  sha256=digest(selected),
                  by_tag={tag:digest(v for v in selected if v[1]==tag) for tag in TAGS},
                  unprefixed_sha256=digest((a,t.split(":")[1],v) for a,t,v in selected))
    if OUTPUT.exists():
        if json.loads(OUTPUT.read_bytes()) != result:
            raise ValueError("Existing receipt differs. No files modified.")
    else:
        with OUTPUT.open("x", encoding="utf-8") as receipt:
            json.dump(result, receipt, indent=2, sort_keys=True)
            receipt.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
