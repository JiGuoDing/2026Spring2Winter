"""Compare the seven days either side of an already published weekly peak.

Run python -B -m briefing.after --capture once on a host with gpu04 access.
Without --capture verification uses local receipts only.
"""
import argparse
from datetime import date
from pathlib import Path
from statistics import median

from briefing import after_worker as worker
from expanded.wiki import _instant,_digest
from longscan.site_run import REMOTE,DAY,ROOT,RESULTS,remote,digest
from seasonal import peaks
from seasonal.peak_worker import check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"briefing_after"
WORKER = HERE/"after_worker.py"
SQL = HERE/"sql/after_peak.sql"
SOURCE = RESULTS/"longscan_web/report.json"
RANK,SCOPE = peaks.RANK,peaks.SCOPE
REVIEW = TOOL = worker.TOOL
TOOLS = (RANK,TOOL)
COLUMNS = {RANK:peaks.COLUMNS[RANK],TOOL:worker.COLUMNS}
SQL_HASHES = {RANK:digest(peaks.HERE/"sql"/(RANK+".sql")),TOOL:digest(SQL)}
WEEKS = tuple(str(date(2025,1,20)+i*7*DAY) for i in range(4))


def calendar(start):
    check(start in WEEKS,"Unsupported reference week")
    lo = date.fromisoformat(start)
    stop = lo+7*DAY
    # Keep the first verified daily snapshot of that weekly result. The first
    # reachable date in this February benchmark is February 1, never January.
    rank_at = max(stop+DAY,date(2025,2,1))
    check(peaks.week(rank_at)["start"]==start,"Changed week selection")
    return dict(start=start,stop=str(stop),parent_asof=str(rank_at),detail_asof=str(stop+8*DAY))


def latest(at):
    """Explicit week selector for the most recent fully visible follow-up."""
    day = str(_instant(at).date())
    choices = [start for start in WEEKS if calendar(start)["detail_asof"]<=day]
    check(choices,"No signed peak week with seven released following days yet")
    return dict(week_start=choices[-1])


def _midnight(d):
    return d+"T00:00:00Z"


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in TOOLS and type(params) is dict and params.keys()=={"week_start"}
          and type(params["week_start"]) is str,"Only an explicit peak week is accepted")
    # Authorization on the actual request is required even for a historical result.
    peaks.text(RANK,{},at,tenant,scope)
    w = calendar(params["week_start"])
    check(w["detail_asof"]<=str(_instant(at).date()),"Peak follow-up is not released")
    return w


def text(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    prompt = peaks.text(RANK,{},_midnight(w["parent_asof"]),tenant,scope)
    if tool==TOOL:
        prompt["zh"] += ("再按榜单原序比较每个页号峰值日前七天和后七天的网页访问量，峰值日不计。"
                         "按相同星期几配对，峰后第 7 天与峰前第 7 天配对。列峰值日、两侧各有记录的天数和完整配对数。"
                         "单侧七天齐全才列该侧总量，七对齐全才列后减前及上涨天数。"
                         "另列峰后第 5 至 7 天相对对应三天的合计增量，仅需这三对齐全。缺失留空。")
        prompt["en"] += (" In rank order compare web views over the seven days before and the seven days after "
                         "each peak, excluding the peak. Pair by weekday, matching day +7 to day -7. Show peak "
                         "date, observed days on each side and number of complete pairs. Only give a side's total "
                         "when all seven days are observed. Give after minus before and the number of days up "
                         "only with seven complete pairs. Also give the total change on days +5 through +7 if "
                         "those three pairs are complete. Leave missing values blank.")
    return prompt


def _first(w,tenant):
    parent = peaks.execute(RANK,{},_midnight(w["parent_asof"]),tenant,SCOPE)
    check(parent["verified"] and parent["snapshot"]==f"weekly/{SCOPE}/{w['start']}/{w['stop']}"
          and parent["first"] and not parent["second"],"Unexpected parent")
    return parent


def _payload(windows,audit):
    known = peaks.read(SOURCE)["inputs"]
    pins = {}
    for w,rank in windows:
        for d in worker.days(rank):
            key = d.strftime("%Y%m%d")
            pins[key] = known[key]["sha256"]
    return dict(root=REMOTE,sql=SQL.read_text(encoding="utf8"),windows=windows,views=pins,audit=audit)


def _inputs():
    records = [Path(__file__),SQL,WORKER,SOURCE,peaks.OUT/"manifest.json",peaks.OUT/"measurements.json"]
    originals = peaks.inputs()
    check(peaks.read(peaks.OUT/"manifest.json")["inputs"]==originals,"Original source changed")
    return {**originals,**{f.relative_to(ROOT).as_posix():digest(f) for f in records}}


def _check(w,rank,record):
    result = record["tools"][TOOL]
    days = [d.strftime("%Y%m%d") for d in worker.days(rank)]
    check(record["span"]==w and record["days"]==days and record["config"]==worker.CONFIG
          and result["ns"]>0 and len(result["rows"])==len(rank)==20,"Wrong period or scope")
    for i,(head,row) in enumerate(zip(rank,result["rows"],strict=True),1):
        check(row[:3]==[i,*head[:2]],"Different parent or order")
        before,after,paired,lo,hi,delta,up,last = row[3:]
        check(0<=paired<=min(before,after)<=max(before,after)<=7 and paired>=before+after-7,
              "Invalid coverage")
        check((lo is None)==(before<7) and (hi is None)==(after<7),"Incomplete side treated as total")
        if paired==7:
            check(hi-lo==delta and 0<=up<=7 and last is not None,"Wrong full-window change")
        else:
            check(delta is None and up is None and (paired>=3 or last is None),"Unverified change")
    return result


def _report(data):
    old = {w["span"]["start"]:w for w in peaks.read(peaks.OUT/"measurements.json")["windows"]}
    known = peaks.read(SOURCE)["inputs"]
    checks = []
    windows = []
    for start,first,obs in zip(WEEKS,data["parents"],data["windows"],strict=True):
        w = calendar(start)
        rank = first["first"]
        prior = old[start]
        check(prior["span"]["asof"]==w["parent_asof"] and first["verified"] and
              first["snapshot"]==f"weekly/{SCOPE}/{start}/{w['stop']}" and first["first_ns"]>0 and
              rank==prior["reference"]["rank"]==prior["tools"][RANK]["rows"] and
              obs["duckdb"]==prior["duckdb"],"Parent differs from independent weekly reference")
        measured = _check(w,rank,obs)
        result = measured["rows"]
        check(result==measured["reference"],"Detail differs from Python")
        windows.append([w,rank])
        checks.append(dict(**w,parent_snapshot=first["snapshot"],parent_sha256=_digest(rank),
                           first_ns=first["first_ns"],second_ns=measured["ns"],sql_calls=first["sql_calls"]+1,
                           total=len(result),complete=sum(r[5]==7 for r in result),
                           positive=sum(r[8] is not None and r[8]>0 for r in result),
                           negative=sum(r[8] is not None and r[8]<0 for r in result),
                           unchanged=sum(r[8]==0 for r in result),last_complete=sum(r[10] is not None for r in result),
                           source_rows=sum(known[d]["rows"] for d in obs["days"]),
                           text={t:text(t,dict(week_start=start),_midnight(w["detail_asof"]),"alpha") for t in TOOLS}))
    views = _payload(windows,True)["views"]
    check(data["host"]=="gpu04" and views==data["views"],"Changed partitions")
    return dict(windows=checks,views=views,columns=COLUMNS,sql_sha256=SQL_HASHES,
                latest_by_arrival={str(day):latest(_midnight(str(day)))["week_start"] if day.day>=4 else None
                                   for day in peaks.DAYS},
                totals={k:sum(r[k] for r in checks) for k in
                        ("total","complete","positive","negative","unchanged","last_complete","sql_calls")},
                median_ns={k:median(r[k] for r in checks) for k in ("first_ns","second_ns")},
                distinct_source_rows=sum(known[d]["rows"] for d in views),scope=SCOPE,config=worker.CONFIG,
                timing="One live execution per historical week. SQL execution through fetch, excluding SHA, SSH and verification.",
                availability="UTC midnight snapshots. First four signed weekly peaks with full next-week availability in February. "
                             "No eligible signed week for February 1 through 3. One record per page-day suffices.",
                weekday_pairs="Compare +1..+6 to -6..-1 respectively, and +7 to -7. The peak is not included.",
                evidence="Signed rank compared with old independent reference. Python weekday lookup on raw observations.",
                units="Web views by positive logged ID. Peak baseline and excess in the parent are doubled integers.",
                cache_measured=False,requests_generated=False)


def verify():
    manifest = peaks.read(OUT/"manifest.json")
    check(manifest["inputs"]==_inputs() and set(manifest["files"])=={"report.json","measurements.json"},
          "Changed inputs or evidence layout")
    for name,pin in manifest["files"].items():
        check(pin==digest(OUT/name),"Changed output")
    data = peaks.read(OUT/"measurements.json")
    check(_report(data)==peaks.read(OUT/"report.json"),"Different report")
    return data


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    parent = _first(w,tenant)
    output = dict(parent,parent_asof=w["parent_asof"],week_start=w["start"],parent_snapshot=parent["snapshot"])
    if tool==RANK:
        return output
    witness = verify()
    entry, = [r for r in witness["windows"] if r["span"]==w]
    live, = remote(WORKER,_payload([[w,parent["first"]]],False))
    result = _check(w,parent["first"],live)
    check(live["duckdb"]==entry["duckdb"] and result["rows"]==entry["tools"][TOOL]["reference"],
          "Live response differs")
    return dict(output,second=result["rows"],second_ns=result["ns"],sql_calls=parent["sql_calls"]+1,
                detail_asof=w["detail_asof"],detail_days=live["days"])


def capture():
    if (OUT/"manifest.json").exists():
        return verify()
    inputs = _inputs()
    windows,parents = [],[]
    for start in WEEKS:
        w = calendar(start)
        parent = _first(w,"alpha")
        parents.append(parent)
        windows.append([w,parent["first"]])
    payload = _payload(windows,True)
    results = remote(WORKER,payload)
    data = dict(host="gpu04",windows=results,parents=parents,views=payload["views"])
    report = _report(data)
    check(inputs==_inputs(),"Source drift during validation")
    OUT.mkdir(exist_ok=True)
    check(not any(OUT.iterdir()),"Partial evidence exists")
    peaks.write(OUT/"measurements.json",data)
    peaks.write(OUT/"report.json",report)
    peaks.write(OUT/"manifest.json",dict(inputs=inputs,files={name:digest(OUT/name)
                                    for name in ("measurements.json","report.json")}))
    return verify()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true")
    args = parser.parse_args()
    data = capture() if args.capture else verify()
    print(_report(data)["totals"])
