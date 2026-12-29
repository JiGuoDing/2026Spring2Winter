"""Second-week persistence on the original, explicitly selected peak_week.

Run python -B -m revisit.return_visit --capture once from dataset/history.
Omit --capture to verify local evidence without contacting the archive.
"""
import argparse
from datetime import date
from pathlib import Path
from statistics import median

from briefing import after
from expanded.wiki import _digest,_instant
from longscan.site_run import DAY,REMOTE,ROOT,RESULTS,digest,remote
from longscan.web import read,write
from revisit import return_worker as worker
from seasonal.peak_worker import check

HERE = Path(__file__).resolve().parent
OUT = RESULTS/"revisit_return"
SQL,WORKER = HERE/"sql/return_visit.sql",HERE/"return_worker.py"
RANK,SCOPE = after.RANK,after.SCOPE
REVIEW = TOOL = worker.TOOL
TOOLS = (RANK,TOOL)
COLUMNS = {RANK:after.COLUMNS[RANK],TOOL:worker.COLUMNS}
SQL_HASHES = {RANK:after.SQL_HASHES[RANK],TOOL:digest(SQL)}
WEEKS = after.WEEKS[:3]
OFFSETS = [[-6,-5,-4,-3,-2,-1,-7],list(range(1,8)),list(range(8,15))]


def calendar(start):
    check(start in WEEKS,"Unsupported second-week peak")
    w = after.calendar(start)
    return dict(w,first_week_asof=w["detail_asof"],detail_asof=str(date.fromisoformat(w["stop"])+15*DAY))


def latest(at):
    d = str(_instant(at).date())
    options = [k for k in WEEKS if calendar(k)["detail_asof"]<=d]
    check(options,"No signed week has two released weeks of follow-up yet")
    return dict(week_start=options[-1])


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in TOOLS,"Unsupported task")
    old = after.bindings(RANK,params,at,tenant,scope)
    w = calendar(old["start"])
    check(w["detail_asof"]<=str(_instant(at).date()),"Second-week records not released")
    return w


def text(tool,params,at,tenant,scope=SCOPE):
    bindings(tool,params,at,tenant,scope)
    prompt = after.text(RANK,params,at,tenant,scope)
    if tool==TOOL:
        prompt["zh"] += ("再按榜单原序复核访问量是否延续到第二周。排除峰值日，取峰前七天、峰后第 1 至 7 天和第 8 至 14 天。"
                         "按峰后第一周日期顺序逐日对齐相同星期几，末组对齐峰前第 7 天、峰后第 7 天与第 14 天。"
                         "列峰值日、各段有记录天数、访问总量和逐日访问量。分别列两周各自减峰前、第二周减第一周的总量差，"
                         "以及第二周高于峰前的对应天数。缺测不补零，单段七天齐全才列总量，比较仅在所涉两段齐全时报告。")
        prompt["en"] += (" In rank order check whether traffic remained elevated in week two. Exclude the peak day. "
                         "Compare the seven preceding days with days +1 to +7 and +8 to +14. Match the same "
                         "weekdays in the order of week one, ending with days -7, +7 and +14. Give peak date, "
                         "observed days, total views and daily views per period. Report each week's total minus "
                         "the pre-peak total, week two minus week one, and the number of days in week two above "
                         "the matched pre-peak day. Leave missing observations blank. Report a total only for "
                         "seven observed days and a comparison only when both periods are complete.")
    return prompt


def _inputs():
    files = [Path(__file__),WORKER,SQL,after.OUT/"manifest.json",after.OUT/"measurements.json",after.OUT/"report.json"]
    return {**after._inputs(),**{p.relative_to(ROOT).as_posix():digest(p) for p in files}}


def _payload(windows,audit):
    known = read(after.SOURCE)["inputs"]
    days = sorted({d.strftime("%Y%m%d") for _,rank in windows for d in worker.days(rank)})
    return dict(root=REMOTE,windows=windows,audit=audit,sql=SQL.read_text(encoding="utf8"),
                views={d:known[d]["sha256"] for d in days})


def _check(w,rank,record,old):
    result = record["tools"][TOOL]
    check(record["span"]==w and record["days"]==[d.strftime("%Y%m%d") for d in worker.days(rank)]
          and record["config"]==worker.CONFIG and result["ns"]>0 and result["sql_calls"]==1
          and result["status"]=="verified" and len(result["rows"])==len(rank)==len(old)==20,
          "Incomplete or misaligned result")
    for i,(row,parent,prior) in enumerate(zip(result["rows"],rank,old,strict=True),1):
        check(row[:3]==[i,*parent[:2]] and row[:5]==prior[:5],"Rank or peak changed")
        counts,totals,series = row[3:6],row[6:9],row[13:]
        for count,total,values in zip(counts,totals,series,strict=True):
            check(len(values)==7 and count==7-values.count(None)
                  and all(n is None or type(n) is int and n>=0 for n in values)
                  and total==(sum(values) if count==7 else None),"Missing day or wrong total")
        for j,(a,b) in enumerate([(1,0),(2,0),(2,1)],9):
            check(row[j]==(totals[a]-totals[b] if counts[a]==counts[b]==7 else None),"Wrong comparison")
        pairs = [(a,b) for a,b in zip(series[0],series[1])]
        paired = [(a,b) for a,b in pairs if a is not None and b is not None]
        ending = pairs[-3:]
        final = sum(b-a for a,b in ending) if all(None not in v for v in ending) else None
        check(prior[5:]==[len(paired),*totals[:2],row[9],
                          sum(a<b for a,b in paired) if len(paired)==7 else None,final],
              "Changed earlier first-week comparison")
        check(row[12]==(sum(a<b for a,b in zip(series[0],series[2])) if counts[0]==counts[2]==7 else None),
              "Wrong second-week weekday count")
    return result


def _stats(rows):
    def sign(j):
        values = [r[j] for r in rows if r[j] is not None]
        return dict(positive=sum(n>0 for n in values),negative=sum(n<0 for n in values),
                    unchanged=values.count(0),unknown=len(rows)-len(values))
    return dict(total=len(rows),complete=sum(row[3:6]==[7,7,7] for row in rows),
                comparisons={worker.COLUMNS[j]:sign(j) for j in (9,10,11)},
                both_above=sum(all(r[j] is not None and r[j]>0 for j in (9,10)) for r in rows),
                first_only_above=sum(r[9] is not None and r[9]>0 and r[10] is not None and r[10]<=0 for r in rows))


def _report(data):
    old = after.verify()
    source = read(after.SOURCE)["inputs"]
    windows,checks,all_rows = [],[],[]
    for i,(start,parent,record) in enumerate(zip(WEEKS,data["parents"],data["windows"],strict=True)):
        w = calendar(start)
        rank = parent["first"]
        prior = old["windows"][i]
        check(rank==old["parents"][i]["first"] and parent["snapshot"]==old["parents"][i]["snapshot"]
              and parent["verified"] and parent["first_ns"]>0 and parent["parent_asof"]==w["parent_asof"]
              and not parent["second"] and prior["span"]["detail_asof"]==w["first_week_asof"]
              and record["duckdb"]==prior["duckdb"],"Unverified historical peak")
        result = _check(w,rank,record,prior["tools"][after.TOOL]["reference"])
        check(result["rows"]==result["reference"],"Python reference mismatch")
        all_rows.extend(result["rows"])
        windows.append([w,rank])
        checks.append(dict(**w,**_stats(result["rows"]),parent_snapshot=parent["snapshot"],
                           parent_sha256=_digest(rank),first_ns=parent["first_ns"],second_ns=result["ns"],
                           sql_calls=parent["sql_calls"]+1,source_rows=sum(source[d]["rows"] for d in record["days"]),
                           text={t:text(t,dict(week_start=start),after._midnight(w["detail_asof"]),"alpha")
                                 for t in TOOLS}))
    views = _payload(windows,True)["views"]
    check(data["host"]=="gpu04" and data["views"]==views,"Input archive changed")
    return dict(windows=checks,totals=_stats(all_rows),views=views,columns=COLUMNS,sql_sha256=SQL_HASHES,
                distinct_source_rows=sum(source[d]["rows"] for d in views),config=worker.CONFIG,scope=SCOPE,
                sql_calls=sum(r["sql_calls"] for r in checks),requests_generated=False,cache_measured=False,
                latest_by_arrival={str(d):latest(after._midnight(str(d)))["week_start"] if d.day>=11 else None
                                   for d in after.peaks.DAYS},
                median_ns={key:median(r[key] for r in checks) for key in ("first_ns","second_ns")},
                offsets_from_peak_utc=dict(zip(worker.COLUMNS[13:],OFFSETS,strict=True)),
                availability="UTC daily release 48 hours after each observation day starts. The first signed "
                             "peak week with all possible +14 days available matures on February 11.",
                units="Observed web views for logged IDs. List positions can include the same ID across weeks. "
                      "The parent uses twice the baseline and excess. Changes are descriptive, not causal.",
                missing="Blank daily visits for missing days, blank incomplete totals and comparisons. A real "
                        "zero is observed. Any unaffected complete pair of weeks remains comparable.",
                timing="One run per distinct mature week. SQL execute through fetchall, excluding transport, "
                       "hash validation and Python recomputation. No cold-cache control.",
                evidence="Python weekday matching of raw records and exact cross-check of all prior peak_after fields.")


def verify():
    manifest = read(OUT/"manifest.json")
    check(manifest["inputs"]==_inputs() and set(manifest["files"])=={"report.json","measurements.json"},
          "Changed inputs or evidence layout")
    for key,pin in manifest["files"].items():
        check(digest(OUT/key)==pin,"Evidence mismatch")
    data = read(OUT/"measurements.json")
    check(_report(data)==read(OUT/"report.json"),"Changed report")
    return data


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    parent = after.execute(RANK,params,at,tenant,scope)
    if tool==RANK:
        return parent
    if not parent["first"]:
        return dict(parent,status="empty_parent_skipped",detail_asof=w["detail_asof"])
    data = verify()
    i = WEEKS.index(w["start"])
    check(parent["first"]==data["parents"][i]["first"] and parent["snapshot"]==data["parents"][i]["snapshot"],
          "Wrong antecedent")
    live, = remote(WORKER,_payload([[w,parent["first"]]],False))
    prior = read(after.OUT/"measurements.json")["windows"][i]["tools"][after.TOOL]["reference"]
    detail = _check(w,parent["first"],live,prior)
    expected = data["windows"][i]
    check(detail["rows"]==expected["tools"][TOOL]["reference"] and live["duckdb"]==expected["duckdb"],
          "Live result differs")
    return dict(parent,second=detail["rows"],second_ns=detail["ns"],sql_calls=parent["sql_calls"]+1,
                detail_asof=w["detail_asof"],detail_days=live["days"])


def capture():
    if (OUT/"manifest.json").exists():
        return verify()
    inputs = _inputs()
    windows,parents = [],[]
    for start in WEEKS:
        w = calendar(start)
        parent = after.execute(RANK,dict(week_start=start),after._midnight(w["detail_asof"]),"alpha")
        windows.append([w,parent["first"]])
        parents.append(parent)
    payload = _payload(windows,True)
    data = dict(host="gpu04",parents=parents,windows=remote(WORKER,payload),views=payload["views"])
    report = _report(data)
    check(inputs==_inputs(),"Input drift during capture")
    OUT.mkdir(exist_ok=True)
    check(not any(OUT.iterdir()),"Existing incomplete output")
    write(OUT/"report.json",report)
    write(OUT/"measurements.json",data)
    write(OUT/"manifest.json",dict(inputs=inputs,files={k:digest(OUT/k) for k in ("report.json","measurements.json")}))
    return verify()


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true")
    args = parser.parse_args()
    result = capture() if args.capture else verify()
    print(_report(result)["totals"])
