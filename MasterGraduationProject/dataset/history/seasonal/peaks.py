"""Weekly traffic review by positive logged page ID."""
from datetime import datetime,date
from statistics import median
from affinity.workflows import RULES
from expanded.wiki import _instant
from seasonal.peak_worker import RANK,HOURS,check,proves
from seasonal.peak_run import (HERE,OUT,WORKER,ROOT,RESULTS,DAYS,DAY,read,write,remote,
                               digest,pins,payload,week)

TOOLS = (RANK,HOURS)
SCOPE = "web_page_ids"
COLUMNS = {RANK:"page_id peak_day peak_views twice_baseline twice_excess weekly".split(),
           HOURS:"position page_id start_hour three_hours daily".split()}


def text(tool,params,at,tenant,scope=SCOPE):
    check(scope==SCOPE and tool in TOOLS and type(params) is dict and not params,"No supplied IDs or dates")
    clock = _instant(at)
    if not any(t==tenant and d=="wiki" and datetime.fromisoformat(a)<=clock<datetime.fromisoformat(b)
               for t,d,a,b in RULES):
        raise PermissionError("Inactive wiki scope")
    w = week(clock.date())
    lo,hi = w["start"],date.fromisoformat(w["stop"])-DAY
    zh = (f"做英文维基百科 {lo} 至 {hi} 这个 UTC 自然周的流量复盘。按日志正页号合计桌面和移动网页访问，"
          "不含应用端，七天每天都须有网页记录。找出访问量最高的一天，并列取最早一天。"
          "以其余六天访问量的中位数为基线，按峰值超出基线的次数降序列前 20，限正增量，同分按页号升序。"
          "给出页号、峰值日、当日访问量、基线、超出量及周总量。")
    en = (f"Review English Wikipedia traffic for the UTC week {lo} through {hi}. Sum desktop and mobile web views "
          "by positive logged page ID, excluding apps. Require a web record each day. Pick the earliest peak day "
          "in a tie. Rank the top 20 by positive excess over the median of the other six days, largest first, "
          "then page ID ascending. Give ID, peak date and views, baseline, excess and weekly total.")
    if tool==HOURS:
        zh += ("再按榜单顺序列出每个峰值日内访问最集中的连续三个整小时，给出 UTC 开始小时、三小时访问量及当日总量。"
               "不跨日，并列取最早时段。")
        en += (" In rank order identify the busiest three consecutive whole hours within each peak day. Give UTC "
               "start hour, views in those hours and daily total. Resolve ties by earliest start. Do not cross midnight.")
    return dict(zh=zh,en=en)


def verify():
    p = payload()
    data = read(OUT/"measurements.json")
    check(data["host"]=="gpu04" and all(data[k]==v for k,v in pins(p).items()),"Measurement input changed")
    timings = {k:[] for k in TOOLS}
    ids = set()
    for w,entry in zip(p["spans"],data["windows"],strict=True):
        rank,detail = [entry["tools"][k]["rows"] for k in TOOLS]
        ref = entry["reference"]
        check(w==entry["span"] and rank==ref["rank"] and detail==ref["hours"] and
              len(rank)==len(detail)==len({r[0] for r in rank})==20,"Reference or calendar mismatch")
        check(rank==sorted(rank,key=lambda r:(-r[4],r[0])) and proves(rank,entry["proof"]["upper"]) and
              proves(rank,ref["upper"]),"Unproven order")
        for i,((page,d,n,m,x,total),(pos,page2,hr,three,den)) in enumerate(zip(rank,detail),1):
            check(w["start"]<=d<w["stop"] and page==page2>0 and n==den<=total and x==2*n-m>0 and
                  m>=0 and pos==i and 0<=hr<=21 and 0<three<=n,"Row mismatch")
            ids.add(page)
        for k in TOOLS:
            val = entry["tools"][k]["ns"]
            check(val>0,"No timing")
            timings[k].append(val)
    check(len(p["spans"])==5 and len(p["views"])==35,"Incomplete weeks")
    return dict(coverage=[week(d) for d in DAYS],columns=COLUMNS,days=p["views"],
                rows_in_source_partitions=sum(v["rows"] for v in p["views"].values()),
                unique_logged_ids=len(ids),ns={k:dict(median=median(v),values=v) for k,v in timings.items()},
                sql_calls=sum(1+len(x["proof"]["limits"]) for x in data["windows"]),
                verified_tables=10,requests_generated=False,cache_measured=False,
                units="Divide twice_baseline and twice_excess by 2 for views. Hour spans are [start,start+3) UTC.",
                reference="Full weekly total versus union of daily leaders. Strict upper bounds and Python raw-row recomputation.",
                timing="One run per window, execute through fetch, excluding hashes, reference and SSH.")


def inputs():
    files = [WORKER,HERE/"peak_run.py",HERE/"peaks.py",*(HERE/"sql"/(k+".sql") for k in TOOLS),
             ROOT/"longscan/site_run.py",ROOT/"longscan/web.py",ROOT/"expanded/wiki.py",
             ROOT/"affinity/workflows.py",RESULTS/"longscan_web/report.json",RESULTS/"filing_business_v1.json",
             RESULTS/"priorHistory01.json",RESULTS/"febdays540.json"]
    return {p.relative_to(ROOT).as_posix():digest(p) for p in files}


def execute(tool,params,at,tenant,scope=SCOPE):
    text(tool,params,at,tenant,scope)
    m = read(OUT/"manifest.json")
    check(m["inputs"]==inputs() and m["files"]["measurements.json"]==digest(OUT/"measurements.json"),
          "Evidence has changed")
    p = payload(_instant(at).date(),tool==HOURS)
    observed, = remote(WORKER,p)
    w, = p["spans"]
    expected, = [r for r in read(OUT/"measurements.json")["windows"] if r["span"]["start"]==w["start"]]
    tools = observed["tools"]
    check(observed["span"]==w and observed["duckdb"]==expected["duckdb"] and set(tools)=={tool,RANK}
          and all(tools[k]["rows"]==expected["tools"][k]["rows"] for k in tools),"Live result differs")
    return dict(first=tools[RANK]["rows"],second=tools[HOURS]["rows"] if HOURS in tools else [],
                first_ns=tools[RANK]["ns"],second_ns=tools.get(HOURS,{}).get("ns"),
                sql_calls=len(observed["proof"]["limits"])+int(HOURS in tools),
                snapshot=f"weekly/{scope}/{w['start']}/{w['stop']}",verified=True,status="verified")


if __name__=="__main__":
    report = verify()
    write(OUT/"report.json",report)
    write(OUT/"manifest.json",dict(inputs=inputs(),files={k:digest(OUT/k) for k in ("measurements.json","report.json")}))
    print(report["rows_in_source_partitions"],report["unique_logged_ids"],report["ns"])
