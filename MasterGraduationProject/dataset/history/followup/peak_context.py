"""Retain the verified weekly ranking. Compare week two with two prior baselines.

Run python -B -m followup.peak_context --capture once from dataset/history.
Omit --capture for local verification only.
"""
import argparse
from datetime import date
from pathlib import Path
from statistics import median

from expanded.wiki import _digest
from followup import peak_worker as worker
from longscan.site_run import DAY,REMOTE,ROOT,RESULTS,digest,remote
from longscan.web import read,write
from revisit import return_visit as old
from seasonal import weekdays
from seasonal.peak_worker import check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"followup_peak"
SQL,WORKER = HERE/"sql/peak_context.sql",HERE/"peak_worker.py"
RANK,SCOPE,WEEKS = old.RANK,old.SCOPE,old.WEEKS
latest,calendar = old.latest,old.calendar
TOOL = REVIEW = worker.TOOL
TOOLS = (RANK,TOOL)
COLUMNS = {RANK:old.COLUMNS[RANK],TOOL:worker.COLUMNS}
SQL_HASHES = {RANK:old.SQL_HASHES[RANK],TOOL:digest(SQL)}
HISTORY_OFFSETS = [[i-7*k for k in range(4)] for i in old.OFFSETS[0]]


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in TOOLS,"Unknown peak task")
    return old.bindings(RANK,params,at,tenant,scope)


def text(tool,params,at,tenant,scope=SCOPE):
    bindings(tool,params,at,tenant,scope)
    prompt = old.text(RANK,params,at,tenant,scope)
    if tool==TOOL:
        prompt["zh"] += ("再按榜单顺序核查峰后第 8 至 14 天的网页访问量。按这七天的顺序，对照峰前七天及峰前 28 天"
                         "内相同星期几的四次访问量中位数，峰值日不计。列峰值日期、每天的访问量、四次历史量（从近到远）"
                         "及每日中位数。列三组可用天数和各自合计，再给出第二周分别减去两组基线的总量差，"
                         "以及高于各自基线的天数。历史四次齐全才给该日中位数，每组七天齐全才合计，"
                         "仅对两侧齐全的组做周比较。缺测留空，不补零。")
        prompt["en"] += (" In rank order review web views on days +8 to +14 after each peak. In that order "
                         "compare each day to the matched weekday in the seven preceding days and to the median "
                         "of the four matching weekdays in the preceding 28 days. Exclude the peak itself. Show "
                         "peak date, daily views, all four earlier counts newest first, and daily medians. Give "
                         "available days and total for each series, week two minus each baseline, and days above "
                         "each baseline. Require all four observations per median and all seven days per total. "
                         "Only compare complete weeks. Leave missing values blank.")
    return prompt


def _sources():
    info = read(old.after.SOURCE)["inputs"]
    prior = read(RESULTS/"priorHistory01.json")["days"]
    first = date.fromisoformat(WEEKS[0])-28*DAY
    for j in range(21):
        key = (first+j*DAY).strftime("%Y%m%d")
        receipt = read(weekdays.source(key))
        check(receipt["host"]=="gpu04","Unexpected upload host")
        pin = receipt["hashes"][f"phase2_20261225/partitions/views/{key}.parquet"]
        info[key] = dict(sha256=pin,rows=prior[key]["rows"])
    return info


def _inputs():
    files = [Path(__file__),WORKER,SQL,RESULTS/"priorHistory01.json",ROOT/"seasonal/weekdays.py",
             *(folder/name for folder in (old.OUT,weekdays.OUT)
               for name in ("measurements.json","report.json","manifest.json"))]
    files.extend(weekdays.source(d) for d in _sources() if d<"20250113")
    return {**old._inputs(),**weekdays.inputs(),**{f.relative_to(ROOT).as_posix():digest(f) for f in files}}


def _payload(windows,audit):
    source = _sources()
    days = sorted({d.strftime("%Y%m%d") for _,rank in windows for d in worker.days(rank)})
    return dict(root=REMOTE,windows=windows,audit=audit,sql=SQL.read_text(encoding="utf8"),
                views={d:source[d]["sha256"] for d in days})


def _check(w,rank,record,prior,matching):
    result = record["tools"][TOOL]
    check(record["span"]==w and record["days"]==[d.strftime("%Y%m%d") for d in worker.days(rank)]
          and record["config"]==worker.CONFIG and result["ns"]>0 and result["sql_calls"]==1
          and result["status"]=="verified" and len(result["rows"])==len(rank)==20,
          "Different snapshot, scope or size")
    for i,(row,head,v,prev) in enumerate(zip(result["rows"],rank,prior,matching,strict=True),1):
        check(row[:3]==v[:3]==[i,*head[:2]] and row[:2]==prev[:2],"Parent or ordering mismatch")
        check([row[k] for k in (3,4,6,7,9,11,13,14)]==[v[k] for k in (3,5,6,8,10,12,13,15)],
              "Earlier seven-day comparison changed")
        before,second,baseline,history = row[13:]
        check(history[-1]==prev[2:6] and baseline[-1]==prev[7],"Peak weekday history changed")
        for b,med,h in zip(before,baseline,history,strict=True):
            check(len(h)==4 and b==h[0] and all(n is None or type(n) is int and n>=0 for n in h),
                  "Invalid prior observations")
            check(med==(None if None in h else sum(sorted(h)[1:3])),"Invalid median")
        check(len(baseline)==7 and row[5]==7-baseline.count(None)
              and row[8]==(sum(baseline) if row[5]==7 else None),"Invalid baseline")
        full = row[4]==row[5]==7
        check(row[10]==(2*row[7]-row[8] if full else None) and
              row[12]==(sum(2*x>y for x,y in zip(second,baseline,strict=True)) if full else None),
              "Incorrect weekly difference")
    return result


def _stats(rows):
    paired = [r for r in rows if r[9] is not None and r[10] is not None]
    discordant = [r for r in paired if r[9]<0 and r[11]>=4]
    def sign(x):
        return (x>0)-(x<0)
    return dict(total=len(rows),comparable=len(paired),incomplete=len(rows)-len(paired),
                complete_daily_baselines=sum(r[5] for r in rows),
                before_positive=sum(r[9]>0 for r in paired),median_positive=sum(r[10]>0 for r in paired),
                median_negative=sum(r[10]<0 for r in paired),median_equal=sum(r[10]==0 for r in paired),
                changes_sign=sum(sign(r[9])!=sign(r[10]) for r in paired),
                negative_to_positive=sum(r[9]<0<r[10] for r in paired),
                positive_to_negative=sum(r[10]<0<r[9] for r in paired),
                earlier_negative_with_majority_up=len(discordant),
                now_positive_in_that_group=sum(r[10]>0 for r in discordant))


def _report(data):
    prior = old.verify()
    weekdays.verify()
    original = read(weekdays.OUT/"measurements.json")
    source = _sources()
    windows,checks,rows = [],[],[]
    for i,(start,first,obs) in enumerate(zip(WEEKS,data["parents"],data["windows"],strict=True)):
        w = calendar(start)
        rank = first["first"]
        anchor = prior["parents"][i]
        check(first["verified"] and rank==anchor["first"] and first["snapshot"]==anchor["snapshot"]
              and first["parent_asof"]==w["parent_asof"] and first["first_ns"]>0 and not first["second"]
              and obs["duckdb"]==prior["windows"][i]["duckdb"],"Unexpected historical rank")
        previous = prior["windows"][i]["tools"][old.TOOL]["reference"]
        matching = original["windows"][i]["tools"][weekdays.TOOL]["reference"]
        result = _check(w,rank,obs,previous,matching)
        check(result["rows"]==result["reference"],"Independent reference mismatch")
        windows.append([w,rank])
        rows.extend(result["rows"])
        checks.append(dict(**w,**_stats(result["rows"]),parent_sha256=_digest(rank),parent_snapshot=first["snapshot"],
                           first_ns=first["first_ns"],second_ns=result["ns"],sql_calls=first["sql_calls"]+1,
                           source_rows=sum(source[d]["rows"] for d in obs["days"]),
                           text={k:text(k,dict(week_start=start),old.after._midnight(w["detail_asof"]),"alpha")
                                 for k in TOOLS}))
    views = _payload(windows,True)["views"]
    check(data["host"]=="gpu04" and data["views"]==views,"Unverified source")
    return dict(windows=checks,totals=_stats(rows),scope=SCOPE,views=views,columns=COLUMNS,sql_sha256=SQL_HASHES,
                distinct_source_rows=sum(source[d]["rows"] for d in views),config=worker.CONFIG,
                sql_calls=sum(r["sql_calls"] for r in checks),requests_generated=False,cache_measured=False,
                latest_by_arrival=read(old.OUT/"report.json")["latest_by_arrival"],
                median_ns={key:median(r[key] for r in checks) for key in ("first_ns","second_ns")},
                offsets_from_peak_utc=dict(before_by_day=old.OFFSETS[0],second_by_day=old.OFFSETS[2],
                                           history_by_day=HISTORY_OFFSETS),
                units="Integer views by logged ID. Divide every twice_* value by 2, including daily median lists. "
                      "Sum seven daily medians for the weekly baseline. Repeated IDs count by rank position.",
                missing="Require all four observations per weekday median. A weekly comparison requires both "
                        "seven-day series. Sign comparisons use only positions with both weekly differences.",
                timing="Once per mature week. SQL through fetchall excluding SSH, digest checks and independent verification.",
                verification="Python weekday matching and rational median plus signed peak_second_week and peak_weekdays. "
                             "Descriptive baseline sensitivity, without causal interpretation.")


def verify():
    manifest = read(OUT/"manifest.json")
    check(manifest["inputs"]==_inputs() and set(manifest["files"])=={"report.json","measurements.json"},
          "Inputs changed")
    for key,pin in manifest["files"].items():
        check(digest(OUT/key)==pin,"Evidence changed")
    data = read(OUT/"measurements.json")
    check(_report(data)==read(OUT/"report.json"),"Different report")
    return data


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    parent = old.execute(RANK,params,at,tenant,scope)
    if tool==RANK:
        return parent
    if not parent["first"]:
        return dict(parent,status="empty_parent_skipped",detail_asof=w["detail_asof"])
    data = verify()
    i = WEEKS.index(w["start"])
    check(parent["first"]==data["parents"][i]["first"] and parent["snapshot"]==data["parents"][i]["snapshot"],
          "Wrong parent")
    live, = remote(WORKER,_payload([[w,parent["first"]]],False))
    previous = read(old.OUT/"measurements.json")["windows"][i]["tools"][old.TOOL]["reference"]
    matching = read(weekdays.OUT/"measurements.json")["windows"][i]["tools"][weekdays.TOOL]["reference"]
    result = _check(w,parent["first"],live,previous,matching)
    expected = data["windows"][i]
    check(result["rows"]==expected["tools"][TOOL]["reference"] and live["duckdb"]==expected["duckdb"],
          "Live result differs")
    return dict(parent,second=result["rows"],second_ns=result["ns"],sql_calls=parent["sql_calls"]+1,
                detail_asof=w["detail_asof"],detail_days=live["days"])


def capture():
    if (OUT/"manifest.json").exists():
        return verify()
    inputs = _inputs()
    windows,parents = [],[]
    for start in WEEKS:
        w = calendar(start)
        parent = old.execute(RANK,dict(week_start=start),old.after._midnight(w["detail_asof"]),"alpha")
        windows.append([w,parent["first"]])
        parents.append(parent)
    # Use one short read-only connection per 47-day window. Keep validated
    # results in memory until all three are available for the joint receipt.
    measurements = []
    for batch in windows:
        record, = remote(WORKER,_payload([batch],True))
        measurements.append(record)
    data = dict(host="gpu04",parents=parents,windows=measurements,views=_payload(windows,True)["views"])
    report = _report(data)
    check(inputs==_inputs(),"Input drift during capture")
    OUT.mkdir(exist_ok=True)
    check(not any(OUT.iterdir()),"Partial evidence exists")
    write(OUT/"report.json",report)
    write(OUT/"measurements.json",data)
    write(OUT/"manifest.json",dict(inputs=inputs,files={n:digest(OUT/n) for n in ("measurements.json","report.json")}))
    return verify()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true")
    args = parser.parse_args()
    capture() if args.capture else verify()
    print(read(OUT/"report.json")["totals"])
