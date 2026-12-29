"""Check whether the peak persists after matching on weekday."""
from statistics import median
from expanded.wiki import _instant
from seasonal import peaks
from seasonal.peak_run import week
from seasonal.weekday_run import (HERE,ROOT,OUT,OLD,PARENT,TOOL,WORKER,SQL,pins,windows,
                                  source,payload,remote,write,read,digest,check,days)

SCOPE = peaks.SCOPE
COLUMNS = "position page_id w1 w2 w3 w4 observed twice_median twice_gap".split()


def text(tool,params,at,tenant,scope=SCOPE):
    check(tool==TOOL,"Unknown weekday query")
    prompt = peaks.text(peaks.RANK,params,at,tenant,scope)
    prompt["zh"] += ("为检查每周固定的流量起伏，再按原顺序列各页号在峰值日之前一、二、三、四周同星期几的网页访问量"
                     "和有记录的天数。缺测留空，仅四天齐全时给出其中位数和峰值日相对该中位数的差额。")
    prompt["en"] += (" To check for a weekly pattern, in rank order show each ID's web views exactly one, two, "
                     "three and four weeks before its peak and the number of observed dates. Leave missing dates blank. "
                     "Only with all four dates give their median and the difference from it to the peak.")
    return prompt


def inputs():
    p = payload(windows(),True)
    existing = read(OLD)["inputs"]
    files = [PARENT,PARENT.parent/"manifest.json",OLD,SQL,WORKER,HERE/"weekday_run.py",HERE/"weekdays.py",
             ROOT/"longscan/site_run.py",*(source(d) for d in p["views"] if d not in existing)]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in files}


def verify():
    p = payload(windows(),True)
    data = read(OUT/"measurements.json")
    check(data["host"]=="gpu04" and all(data[k]==v for k,v in pins(p).items()),"Changed capture")
    timings = []
    complete = positive = 0
    for (w,rank),r in zip(p["windows"],data["windows"],strict=True):
        result = r["tools"][TOOL]
        check(w==r["span"] and r["days"]==[d.strftime("%Y%m%d") for d in days(rank)] and
              result["reference"]==result["rows"] and result["ns"]>0,"Weekday reference")
        timings.append(result["ns"])
        for pos,(a,b) in enumerate(zip(rank,result["rows"],strict=True),1):
            k,page,*rest = b
            n,m,gap = rest[4:]
            check((k,page)==(pos,a[0]) and n==4-rest[:4].count(None),"Wrong parent order")
            if n==4:
                check(m==sum(sorted(rest[:4])[1:3]) and gap==2*a[2]-m,"Unexpected difference")
                positive+=gap>0
                complete+=1
            else:
                check(m is None and gap is None,"Unobserved weekday coerced")
    check(len(timings)==5,"Wrong calendar")
    return dict(columns=COLUMNS,views=p["views"],ns=dict(median=median(timings),values=timings),
                sql_calls=5,verified_tables=5,total_rank_positions=100,complete=complete,positive=positive,
                units="Web views. Divide twice_median and twice_gap by 2. Input comes from the peak_week table.",
                cache_measured=False,requests_generated=False)


def execute(tool,params,at,tenant,scope=SCOPE):
    text(tool,params,at,tenant,scope)
    manifest = read(OUT/"manifest.json")
    check(manifest["inputs"]==inputs() and manifest["files"]["measurements.json"]==digest(OUT/"measurements.json"),
          "Weekday evidence changed")
    parent = peaks.execute(peaks.RANK,params,at,tenant,scope)
    w = week(_instant(at).date())
    result, = remote(WORKER,payload([[w,parent["first"]]],False))
    expected, = [r for r in read(OUT/"measurements.json")["windows"] if r["span"]["start"]==w["start"]]
    detail = result["tools"][tool]
    check(result["span"]==w and result["duckdb"]==expected["duckdb"] and result["days"]==expected["days"]
          and detail["rows"]==expected["tools"][tool]["reference"],"Weekday result mismatch")
    return dict(parent,second=detail["rows"],second_ns=detail["ns"],sql_calls=parent["sql_calls"]+1,
                detail_days=result["days"])


if __name__=="__main__":
    report = verify()
    write(OUT/"report.json",report)
    write(OUT/"manifest.json",dict(inputs=inputs(),files={k:digest(OUT/k) for k in ("measurements.json","report.json")}))
    print(report["complete"],report["positive"],report["ns"])
