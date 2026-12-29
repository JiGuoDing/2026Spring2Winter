"""Verified English Wikipedia revision services over completed calendar months.

From dataset/history run python -B -m seasonal.edits --capture once to obtain
the two full-window measurements. Omit --capture for read-only local checks.
"""
import argparse
from datetime import date,datetime
import hashlib
import json
from pathlib import Path

from affinity.workflows import RULES
from expanded.wiki import HISTORY, _digest, _instant, _require
from longscan import site_run
from seasonal import edit_worker

HERE = Path(__file__).resolve().parent
OUT = HISTORY/"results/seasonal_edits"
SCOPE = "main_revision_ids"
RANK,REVIEW = TOOLS = (edit_worker.RANK,edit_worker.REVIEW)
COLUMNS = {RANK:"page_id floor_num floor_den active_days revisions".split(),
           REVIEW:"position page_id revisions no_chain unknown_digest comparable restored latest_utc".split()}
SQL_PATHS = {name:HERE/"sql"/(name+".sql") for name in TOOLS}
SQL = {k:path.read_text(encoding="utf8") for k,path in SQL_PATHS.items()}
SQL_HASHES = {k:hashlib.sha256(v.encode()).hexdigest() for k,v in SQL.items()}
ARCHIVE = HISTORY/"results/history289_events.json"
EARLIER = HISTORY/"private/logs/gpu04_history289_events_001.json"
WORKER = HERE/"edit_worker.py"
MONTHS = (3,6)


def bindings(tool,params,at,tenant,scope=SCOPE):
    _require(scope==SCOPE and tool in TOOLS and type(params) is dict and params.keys()=={"months"}
             and type(params["months"]) is int and params["months"] in MONTHS,"Expected 3 or 6 completed months")
    when = _instant(at)
    if not any(t==tenant and d=="wiki" and datetime.fromisoformat(a)<=when<datetime.fromisoformat(b)
               for t,d,a,b in RULES):
        raise PermissionError("Inactive wiki permission")
    stop = when.date().replace(day=1)
    months = params["months"]
    _require(stop==edit_worker.END,"Invalid month boundary")
    return dict(months=months,start=str(date(2024,14-months,1)),stop=str(stop))


def text(tool,params,at,tenant,scope=SCOPE):
    args = bindings(tool,params,at,tenant,scope)
    m,lo = args["months"],args["start"]
    zh = (f"查看英文维基百科从 {lo} 到 2025-01-31（含首尾）的 {m} 个完整 UTC 自然月。"
          "按主命名空间日志中的正页号统计正修订号，只看每月都有修订的页号。"
          "用每月有修订的不同日期数除以当月总天数，按各页号最低月占比降序列前 20。"
          "同分依次按全期修订日数、修订次数降序，再按页号升序。"
          "列页号、最低月占比的精确分数、全期修订日数和修订次数。")
    en = (f"Use the {m} full UTC calendar months from {lo} through 2025-01-31 on English Wikipedia. "
          "Group positive revision IDs by positive logged page ID in the main namespace. Require activity "
          "every month. For each month divide days with revisions by days in that month. Rank the top "
          "20 by the lowest monthly fraction descending, then total active days and revision count "
          "descending, then page ID ascending. Show each logged ID, its lowest fraction exactly, "
          "total active days and total revisions.")
    if tool==REVIEW:
        zh += ("再按榜单顺序核查每次修订，要求同页号的父版本、祖父版本均在窗口内，三者不同且沿父链时间不倒退。"
               "分别列修订总数、链不完整或无效数、链完整但缺有效内容摘要数、可比较数。"
               "给出摘要从 A 变为不同的 B 又恢复为 A 的次数和最近一次时间，没有则时间留空。"
               "仅据日志判断内容摘要恢复，不推断操作动机。")
        en += (" In rank order check each revision against its parent and grandparent on that logged ID. "
               "Require three distinct in-window versions in nondecreasing chronological order along the chain. "
               "Show totals, incomplete or invalid chains, complete chains lacking a usable digest, and "
               "comparable chains. Count A to B to A digest restorations with B different from A. Give the "
               "latest such time or leave it blank. Do not infer editor intent.")
    return dict(zh=zh,en=en)


def sources(months):
    recent = json.loads(ARCHIVE.read_bytes())
    prior = json.loads(EARLIER.read_bytes())
    _require(recent["complete"] and prior["host"]=="gpu04"
             and recent["groups"][0]["manifest"]==prior["manifest"],"Incomplete archive")
    pins = {}
    for key in ["2024-%02d"%m for m in range(14-months,13)]+["2025-01"]:
        if key in recent["already_on_host"]:
            pins["partitions/events/"+key+".parquet"] = recent["already_on_host"][key]
        else:
            file = f"history289/events/{key}.parquet"
            pins[file] = prior["hashes"]["phase2_20261225/"+file]
    _require(len(pins)==months,"Missing month")
    return pins


def _run(months,review,audit):
    payload = dict(root=site_run.REMOTE,sources=sources(max(months)),months=list(months),
                   review=review,audit=audit,sql=SQL)
    data, = site_run.remote(WORKER,payload)
    _require(data["host"]=="gpu04" and data["config"]==edit_worker.CONFIG
             and [w["months"] for w in data["windows"]]==list(months),"Unexpected run")
    return data


def _check(row,bounds,review):
    _require(all(row[k]==v for k,v in bounds.items()),"Wrong calendar")
    first,second = row["first"],row["second"]
    ranks = first["rows"]
    _require(first["ns"]>0 and first["columns"]==COLUMNS[RANK] and len(ranks)<=20
             and len(ranks)==len({x[0] for x in ranks})
             and ranks==sorted(ranks,key=lambda r:(-r[1],-r[3],-r[4],r[0]))
             and all(p>0 and 0<num<=den==edit_worker.SCALE and row["months"]<=d<=n
                     for p,num,den,d,n in ranks),"Invalid rank")
    if not (review and ranks):
        _require(second is None,"Unexpected follow-up")
        return
    _require(second["ns"]>0 and second["columns"]==COLUMNS[REVIEW] and len(second["rows"])==len(ranks),
             "Missing detail")
    for ordinal,(detail,head) in enumerate(zip(second["rows"],ranks,strict=True),1):
        pos,p,n,broken,unknown,comparable,count,latest = detail
        _require((pos,p,n)==(ordinal,head[0],head[4]) and broken+unknown+comparable==n
                 and min(broken,unknown,count)>=0 and count<=comparable,"Incorrect accounting")
        _require((count==0 and latest is None) or
                 (count>0 and latest and latest.endswith("Z") and bounds["start"]<=latest[:10]<bounds["stop"]),
                 "Invalid restoration time")


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def _inputs():
    paths = [Path(__file__),WORKER,ARCHIVE,EARLIER,HISTORY/"results/filing_business_v1.json",
             Path(site_run.__file__),HISTORY/"expanded/wiki.py",HISTORY/"affinity/workflows.py",*SQL_PATHS.values()]
    return {p.relative_to(HISTORY).as_posix():_hash(p) for p in paths}


def _report(data):
    _require(data["host"]=="gpu04" and data["config"]==edit_worker.CONFIG and
             [w["months"] for w in data["windows"]]==list(MONTHS),"Incomplete capture")
    partitions = sources(6)
    months = data["months"]
    _require(set(months)=={Path(p).stem for p in partitions},"Incomplete partitions")
    windows = []
    for w in data["windows"]:
        params = dict(months=w["months"])
        at = "2025-02-01T00:00:00Z"
        bounds = bindings(REVIEW,params,at,"alpha")
        _check(w,bounds,True)
        used = [v for m,v in months.items() if bounds["start"][:7]<=m<bounds["stop"][:7]]
        _require(w["verified"] and sum(v["revisions"] for v in used)==w["reference"]["revision_count"]
                 and len(used)==w["months"] and len(w["first"]["rows"])==20,"Missing independent results")
        first,second = w["first"],w["second"]
        windows.append(dict(**bounds,**w["reference"],events=sum(v["events"] for v in used),
            first_ns=first["ns"],second_ns=second["ns"],first_rows=len(first["rows"]),second_rows=len(second["rows"]),
            selected_totals={COLUMNS[REVIEW][i]:sum(r[i] for r in second["rows"]) for i in range(2,7)},
            questions={tool:text(tool,params,at,"alpha") for tool in TOOLS}))
    return dict(coverage="All February 2025 arrivals map to the same month-end cutoff, two distinct horizons.",
                windows=windows,scope=SCOPE,sources=partitions,columns=COLUMNS,sql_sha256=SQL_HASHES,
                sql_calls=4,requests_generated=False,cache_measured=False,duckdb=data["duckdb"],config=data["config"],
                identity="Positive logged IDs, not verified page identities. No editor intent inferred.",
                evidence="Distinct IDs linked by parent ID within the window on the same main-namespace log ID. "
                         "Tied timestamps allowed. Nonzero 31-character lowercase base36 digests required.",
                timing="One execution per horizon on gpu04. DuckDB execute through fetchall after hash and "
                       "partition validation. Excludes SSH, Python verification and preparation. No cold-cache control.",
                reference="Whole-month streams reduced with Python date bitmaps, a bounded heap and parent-ID lookups. "
                          "Verified monthly timestamp coverage and unique positive revision IDs for the entire period.")


def verify():
    manifest = json.loads((OUT/"manifest.json").read_bytes())
    _require(manifest["inputs"]==_inputs() and set(manifest["files"])=={"report.json","measurements.json"},
             "Input drift")
    for file,pin in manifest["files"].items():
        _require(_hash(OUT/file)==pin,"Measurement drift")
    data = json.loads((OUT/"measurements.json").read_bytes())
    _require(_report(data)==json.loads((OUT/"report.json").read_bytes()),"Changed summary")
    return data


def execute(tool,params,at,tenant,scope=SCOPE):
    """Run only the requested service. Match against the independently verified witness."""
    bounds = bindings(tool,params,at,tenant,scope)
    n = bounds["months"]
    audited = verify()
    expected, = [w for w in audited["windows"] if w["months"]==n]
    data = _run([n],tool==REVIEW,False)
    observed, = data["windows"]
    _check(observed,bounds,tool==REVIEW)
    first,second = observed["first"],observed["second"]
    _require(data["duckdb"]==audited["duckdb"] and first["rows"]==expected["first"]["rows"]
             and (second is None or second["rows"]==expected["second"]["rows"]),"Unverified result")
    return dict(tool=tool,scope=scope,first=first["rows"],second=[] if not second else second["rows"],
                sql_calls=1+int(second is not None),first_ns=first["ns"],second_ns=second["ns"] if second else None,
                bounds=bounds,snapshot=f"monthly/{scope}/{bounds['start']}/{bounds['stop']}",
                status="empty_parent_skipped" if tool==REVIEW and not first["rows"] else "verified",
                parent_sha256=_digest(first["rows"]),verified=True)


def capture():
    if (OUT/"manifest.json").exists():
        return verify()
    pins = _inputs()
    measurements = _run(MONTHS,True,True)
    report = _report(measurements)
    _require(pins==_inputs(),"Inputs changed during measurement")
    OUT.mkdir(exist_ok=True)
    _require(not any(OUT.iterdir()),"Partial output exists")
    files = {}
    for name,obj in [("measurements.json",measurements),("report.json",report),
                     ("manifest.json",dict(inputs=pins,files=files))]:
        data = (json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode()
        with (OUT/name).open("xb") as f:
            f.write(data)
        if name!="manifest.json":
            files[name] = hashlib.sha256(data).hexdigest()
    return verify()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true")
    args = parser.parse_args()
    results = capture() if args.capture else verify()
    for row in results["windows"]:
        print(row["months"],row["reference"],row["first"]["ns"],row["second"]["ns"])
