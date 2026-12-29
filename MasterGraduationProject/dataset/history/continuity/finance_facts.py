"""Extract exact standalone balances from signed original and comparative 10-K columns."""
from collections import defaultdict
from datetime import date
import gzip
from hashlib import sha256
import json
import re

from continuity.finance_sources import ARCHIVE, HISTORY, OUT, encoded, pin, require

pin(HISTORY / "business/filings/source_audit.py")
from business.filings import source_audit as strict

ORIGINALS = "b7d33d195848735eb223a2e47c80ce3dc016b5517bd33e2caf61cabd6bd42e5f"
TAGS = ("us-gaap:AssetsCurrent", "us-gaap:LiabilitiesCurrent")


def sources(filings, needed):
    data = {}
    for acc, metadata in needed.items():
        stamp = json.loads((OUT / "originals" / (acc + ".json")).read_bytes())
        require(all(stamp[k] == v for k, v in metadata.items()), "Receipt and SEC index disagree")
        data[acc] = stamp
    require(sha256(encoded({a: s["sha256"] for a, s in data.items()})).hexdigest() == ORIGINALS,
            "Changed preceding originals")
    for acc, current in filings.items():
        data[acc] = dict(sha256=current["sha256"], size=int(current["bytes"]))
    return data


def source_bytes(acc, stamp):
    if "compressed_sha256" in stamp:
        gz = OUT / "originals" / (acc + ".html.gz")
        blob = gzip.decompress(pin(gz, stamp["compressed_sha256"]).read_bytes())
    else:
        blob = (ARCHIVE / (acc + ".html")).read_bytes()
    require(sha256(blob).hexdigest() == stamp["sha256"] and len(blob) == stamp["size"],
            "Changed original 10-K " + acc)
    return blob


def clean(values):
    if not values:
        return None, "no_matching_usd_fact"
    if None in values:
        return None, "unknown_value"
    if len(set(values)) != 1:
        return None, "conflicting_values"
    return values[0], "known"


def inspect(blob, meta, periods):
    parser = strict.etree.XMLParser(no_network=True, resolve_entities=False, recover=False, load_dtd=False,
                                    remove_comments=True)
    root = strict.etree.fromstring(blob, parser)
    def dei(name):
        nodes = root.xpath("//i:nonNumeric[@name=$key]", key="dei:" + name, namespaces=strict.NS)
        values = {(" ".join("".join(n.itertext()).split()), n.get("contextRef")) for n in nodes}
        require(len(values) == 1, f"Missing or conflicting DEI {name} {meta['accession']}")
        return values.pop()
    cik, _ = dei("EntityCentralIndexKey")
    form, _ = dei("DocumentType")
    end_text, context = dei("DocumentPeriodEndDate")
    dates = root.xpath("//x:context[@id=$id]/x:period/x:endDate/text()", id=context, namespaces=strict.NS)
    require((cik.zfill(10), form, dates) == (meta["cik"], "10-K", [meta["period"]]),
            "Owner, form or period mismatch: " + meta["accession"])
    d = date.fromisoformat(meta["period"])
    if "compressed_sha256" in meta:
        require(end_text in (f"December 31, {d.year}", f"12/31/{d.year}") and d.month == 12 and d.day == 31,
                "Unexpected prior filing date text")
    units = {u.get("id") for u in strict.USD(root)
             if u[0].nsmap.get("iso4217") == "http://www.xbrl.org/2003/iso4217"}
    contexts = {}
    for period in periods:
        for c in strict.CONTEXTS(root, period=period):
            owner = c.xpath("normalize-space(x:entity/x:identifier)", namespaces=strict.NS)
            if owner.zfill(10) == meta["cik"]:
                require(c.get("id") not in contexts, "Duplicate context")
                contexts[c.get("id")] = period
    evidence = defaultdict(list)
    for el in strict.FACTS(root):
        tag, ctx = el.get("name"), el.get("contextRef")
        if tag not in TAGS or ctx not in contexts or el.get("unitRef") not in units:
            continue
        valid = re.fullmatch("http://fasb.org/us-gaap/[0-9]{4}", el.nsmap.get("us-gaap", ""))
        n = strict.amount(el) if valid else None
        if n is not None and len(str(abs(n))) > 17:
            n = None
        evidence[contexts[ctx], tag].append(dict(context=ctx, unit=el.get("unitRef"),
                                                element=el.get("id"), usd=n))
    columns = {}
    for period in sorted(periods):
        cols = {}
        for tag in TAGS:
            details = evidence[period, tag]
            number, reason = clean([r["usd"] for r in details])
            cols[tag] = dict(usd=number, reason=reason, evidence=details)
        columns[period] = cols
    return dict(period_text=end_text, columns=columns)


def extract(filings, needed, annual, compare):
    evidence = {}
    for acc, stamp in sorted(sources(filings, needed).items()):
        original = annual[acc]
        periods = {original["period"]} | compare.get(acc, set())
        verified = inspect(source_bytes(acc, stamp), {**original, **stamp}, periods)
        evidence[acc] = dict(**original, sha256=stamp["sha256"], bytes=stamp["size"],
                             added=acc in needed, **verified)
    return evidence
