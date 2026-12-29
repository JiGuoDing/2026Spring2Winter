"""Read immutable filing indexes offline, optionally fetch only missing prior 10-K originals."""
import csv
from datetime import datetime, timedelta, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import time

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent
TIMELINE = HISTORY.parent / "unified_timeline/results"
ARCHIVE = HISTORY.parents[1] / "design/research/public_data_audit_20261224/raw"
BASE = HISTORY / "results/scale_feb_v5"
OUT = HISTORY / "results/continuity_finance"
PINS = {
    TIMELINE / "finance_sources.csv": "54b7d93c739e17594f271e8fb0099edf6be5dab99b103deee7cc1c56b7441276",
    TIMELINE / "finance.csv": "2408e7688aa9766d8b9c71da1289b4990c2f91ba145e1d4a28911fba34865b4d",
    BASE / "dual/summary.json": "ee80c75e623a2082d3152a4c96149b462dbfbd9df8d5a04293b5bea14fdf5451",
    HISTORY / "business/filings/source_audit.py": "9cc3d171882d1365631347a63fbe0a8a01e2661d4dd945e51419e8fb78294126",
}
TOOL = "filings/capital_change_for_reports"


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    with path.open("rb") as f:
        return sha256_file(f)


def sha256_file(stream):
    h = sha256()
    while block := stream.read(1 << 20):
        h.update(block)
    return h.hexdigest()


def pin(path, expected=None):
    require(digest(path) == (expected or PINS[path]), f"Digest mismatch {path.name}")
    return path


def table(name):
    with pin(TIMELINE/name).open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def encoded(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode() + b"\n"


def publish(path, blob):
    if path.exists():
        require(path.read_bytes() == blob, f"Refuse to replace {path.name}")
        return
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as f:
        f.write(blob)


def trace_path():
    summary = json.loads(pin(BASE / "dual/summary.json").read_bytes())
    return pin(BASE / "dual/trace.jsonl.gz", summary["trace_sha256"])


def ready(stamp):
    t = datetime.fromisoformat(stamp)
    require(t.utcoffset() == timedelta(0), "Expected UTC acceptance")
    return (t.date() + timedelta(days=1)).isoformat() + "T00:00:00Z"


def load_sources():
    signed = {r["file"]: r for r in table("finance_sources.csv")}
    filings = {r["accession"]: r for r in table("finance.csv")}
    annual, amendments = {}, {}
    for cik in sorted({f["cik"] for f in filings.values()}):
        def index(name):
            return json.loads(pin(ARCHIVE/name, signed[name]["sha256"]).read_bytes())
        main = cik + ".json"
        record = index(main)
        require(str(record["cik"]).zfill(10) == cik, "CIK index owner")
        listing = record["filings"]
        sections = [(main, listing["recent"])]
        for meta in listing["files"]:
            if meta["filingTo"] >= "2023-01-01":
                sections.append((meta["name"], index(meta["name"])))
        require(min(min(s["filingDate"]) for _, s in sections) <= "2023-01-01", "SEC history cutoff")
        for source, s in sections:
            for i, form in enumerate(s["form"]):
                if form not in ("10-K", "10-K/A") or s["filingDate"][i] < "2023-01-01":
                    continue
                acc, filename = s["accessionNumber"][i], s["primaryDocument"][i]
                require(re.fullmatch("[0-9]{10}-[0-9]{2}-[0-9]{6}", acc)
                        and re.fullmatch("[A-Za-z0-9_.-]+", filename), "Invalid archive name")
                accepted = s["acceptanceDateTime"][i]
                period = s["reportDate"][i]
                url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}/{filename}"
                data = dict(cik=cik, accession=acc, form=form, period=period, accepted=accepted,
                            ready=ready(accepted), source=source, index_sha256=signed[source]["sha256"], url=url)
                if form == "10-K":
                    require(acc not in annual, "Duplicate SEC accession")
                    annual[acc] = data
                else:
                    amendments.setdefault((cik, period), []).append(data)
    for acc, row in filings.items():
        s = annual[acc]
        require((s["cik"], s["period"], s["url"], s["ready"], s["accepted"]) ==
                (row["cik"], row["period"], row["url"], row["assumed_replay_utc"], row["accepted_utc"]),
                "Frozen SEC metadata changed")
    return filings, annual, amendments


def predecessor(annual, current, at):
    require(current["ready"] <= at, "Future target")
    choices = [x for x in annual.values() if x["cik"] == current["cik"] and x["ready"] <= at
               and x["period"] < current["period"]]
    prior = max(choices, key=lambda x: (x["period"], x["ready"], x["accession"]))
    require(prior["period"] >= "2022-12-31", "Insufficient submission history")
    return prior


def missing_targets():
    filings, annual, _ = load_sources()
    needed = {}
    with gzip.open(trace_path()) as f:
        for line in f:
            if TOOL.encode() not in line:
                continue
            row = json.loads(line)
            for cik, acc, old, *_ in row["steps"][1]["rows"]:
                p = predecessor(annual, annual[acc], row["at"])
                require(cik == p["cik"], "CIK mismatch")
                if p["accession"] not in filings:
                    require(old is None, "Prior receipt mismatch")
                    needed[p["accession"]] = p
    require(len(needed) == 15, "Unexpected original count")
    return needed


def download():
    """Interactive, no redirects, no identifier logging, no retries on denied access."""
    from getpass import getpass
    from urllib.request import build_opener, HTTPRedirectHandler, Request
    from urllib.error import HTTPError
    from business.filings.source_audit import etree
    class LocalOnly(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    handler = build_opener(LocalOnly)
    agent = getpass("SEC research User-Agent: ")
    require("@" in agent and agent.isascii() and "\n" not in agent and "\r" not in agent, "Missing SEC contact")
    for acc, meta in sorted(missing_targets().items()):
        raw = OUT / "originals" / (acc + ".html.gz")
        receipt = OUT / "originals" / (acc + ".json")
        if receipt.exists():
            stamp = json.loads(receipt.read_bytes())
            pin(raw, stamp["compressed_sha256"])
            require(stamp["url"] == meta["url"], "Unexpected original")
            continue
        time.sleep(1.5)
        req = Request(meta["url"], headers={"User-Agent": agent, "Accept-Encoding": "identity"})
        try:
            with handler.open(req, timeout=65) as response:
                require(response.status == 200 and response.url == meta["url"], "Unexpected SEC response")
                data = response.read(30_000_001)
        except HTTPError as exc:
            print(acc, "SEC HTTP", exc.code, flush=True)
            if exc.code in (404, 410):
                continue
            break
        except OSError as exc:
            print(acc, type(exc).__name__, flush=True)
            break
        require(10_000 < len(data) <= 30_000_000, "Unexpected size")
        doc = etree.fromstring(data, etree.XMLParser(no_network=True, resolve_entities=False, recover=False))
        require(doc.xpath("count(//*[@name='dei:DocumentPeriodEndDate'])") == 1, "Not an iXBRL filing")
        del doc
        payload = gzip.compress(data, compresslevel=6, mtime=0)
        stamp = dict(**meta, retrieved=datetime.now(timezone.utc).isoformat(), size=len(data),
                     sha256=sha256(data).hexdigest(), compressed_sha256=sha256(payload).hexdigest())
        publish(raw, payload)
        publish(receipt, encoded(stamp))
        print(acc, len(data), stamp["sha256"], flush=True)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--download"]:
        download()
    else:
        print("Required preceding original count:", len(missing_targets()))
