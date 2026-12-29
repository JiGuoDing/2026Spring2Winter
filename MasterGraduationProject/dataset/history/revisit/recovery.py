"""Re-open an explicit weekly decline list without rolling its comparison dates."""
from datetime import date
from statistics import median

from briefing import decline
from expanded.wiki import _instant
from revisit.recovery_run import (WINDOWS,HOURS,NEXT,RANK,SCOPE,OUT,WORKER,SQL,HERE,DAY,
                                  ROOT,plan,archive,remote,read,write,digest,pins,check)

COLUMNS = {RANK:decline.COLUMNS[RANK],
           HOURS:"position page_id twice_gross_loss twice_gross_gain twice_net below_hours date_utc first_hour twice_block_loss".split(),
           NEXT:"position page_id observed twice_baseline original following change twice_remaining_loss days_up days_at_base following_days".split()}


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in COLUMNS and type(params) is dict and set(params)=={"week_start"}
          and type(params["week_start"]) is str and params["week_start"] in WINDOWS,"Unknown week or scope")
    w = WINDOWS[params["week_start"]]
    when = str(_instant(at).date())
    check(when>=w["detail_asof" if tool==NEXT else "asof"],"Records not yet published")
    # Check authorization at the new arrival, even when replaying an older ranking.
    decline.text(RANK,{},at,tenant,scope)
    return w


def text(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    prompt = decline.text(RANK,{},w["asof"]+"T00:00:00Z",tenant,scope)
    if tool==HOURS:
        prompt["zh"] += ("再按原序核对每小时的增减。每个星期几按两端日合计升序、同值按日期升序，取中间两天"
                         "同一 UTC 小时的平均量为基线。列各小时减少量之和、增加量之和、净减少量、低于基线的小"
                         "时数和同一日内净减少最多的连续三小时起始日期、小时及减少量，并列取最早。")
        prompt["en"] += (" In rank order, for each weekday sort the four dates by combined daily views, then date "
                         "ascending. Average the same UTC hour of the two middle dates. Sum hourly losses and gains "
                         "separately, give net loss, count hours below baseline, and give the date, start hour and "
                         "net loss of the worst within-day three-hour window. Break ties by earliest start.")
    if tool==NEXT:
        end = date.fromisoformat(w["stop"])+6*DAY
        prompt["zh"] += (f"再按原榜顺序核对 {w['stop']} 至 {end}，保持上述基线。列次周记录天数和每日访问量。"
                         "仅当七天齐全时列次周总量、较入榜周变化、原基线减次周总量、较入榜周对应日增加的天数"
                         "及达到原对应日基线的天数。负值保留，缺测留空。")
        prompt["en"] += (f" For the same IDs in rank order review {w['stop']} through {end}, keeping those baselines. "
                         "Show days observed and daily views. Only for seven observed days give the new total, "
                         "change from the ranked week, baseline minus new total, days up on that week and days "
                         "at or above the original matched baseline. Keep signed differences and leave gaps blank.")
    return prompt


def inputs():
    files = [HERE/"recovery.py",HERE/"recovery_run.py",WORKER,*SQL.values(),
             *(decline.OUT/k for k in ("manifest.json","report.json","measurements.json","reference.json"))]
    return {**decline.inputs(),**{f.relative_to(ROOT).as_posix():digest(f) for f in files}}


def reconcile(w,rank,goal,rows):
    check(len(rank)==len(rows)==20 and goal in SQL,"Incomplete list")
    for j,(parent,row) in enumerate(zip(rank,rows),1):
        page,base,actual,gap,_ = parent
        check(row[:2]==[j,page] and len(row)==len(COLUMNS[goal]),"Order or projection")
        if goal==HOURS:
            gross,gain,net,hours,dt,hr,worst = row[2:]
            check(gross-gain==net==gap and gain>=0 and 0<hours<=168 and w["week_start"]<=dt<w["stop"]
                  and 0<=hr<=21 and 0<worst<=gross,"Hourly balance")
        else:
            n,b,a,total,change,left,up,at_base,days = row[2:]
            check((a,b)==(actual,base) and len(days)==7 and n==7-days.count(None),"Daily count")
            if n==7:
                check(sum(days)==total and change==total-actual and left==base-2*total
                      and 0<=up<=7 and 0<=at_base<=7,"Following week")
            else:
                check(row[5:10]==[None]*5,"Partial week")


def report():
    check(decline.verify()==read(decline.OUT/"report.json"),"Original ranking")
    data = read(OUT/"measurements.json")
    windows = archive()
    p = plan(windows,True)
    check(data["host"]=="gpu04" and all(data[k]==v for k,v in pins(p).items()),"Archive signature")
    times = {k:[] for k in COLUMNS}
    records = {k:[] for k in SQL}
    for (w,rank,goals),r,t in zip(windows,data["windows"],data["parent"],strict=True):
        expected = plan([[w,rank,goals]],True)["views"]
        check(r["span"]==w and r["days"]==list(expected) and set(r["tools"])==set(goals)
              and r["config"]["threads"]==3 and t["calls"]>=1 and t["ns"]>0,"Calendar or parent")
        times[RANK].append(t["ns"])
        for goal in goals:
            q = r["tools"][goal]
            check(q["rows"]==q["reference"] and q["ns"]>0,"Independent reconstruction")
            reconcile(w,rank,goal,q["rows"])
            records[goal].extend(q["rows"])
            times[goal].append(q["ns"])
    h,n = records[HOURS],records[NEXT]
    check(len(h)==100 and len(n)==80 and len(p["views"])==63,"Windows")
    complete = [r for r in n if r[2]==7]
    return dict(columns=COLUMNS,views=p["views"],windows=list(WINDOWS.values()),
                hourly=dict(total=len(h),distinct_ids=len({r[1] for r in h}),also_gained=sum(r[3]>0 for r in h)),
                recovery=dict(total=len(n),distinct_ids=len({r[1] for r in n}),complete=len(complete),
                              increased=sum(r[6]>0 for r in complete),at_base=sum(r[7]<=0 for r in complete),
                              increased_still_below=sum(r[6]>0 and r[7]>0 for r in complete),
                              increased_minority_days=sum(r[6]>0 and r[8]<=3 for r in complete),
                              at_base_minority_days=sum(r[7]<=0 and r[9]<=3 for r in complete)),
                ns={k:dict(median=median(v),values=v) for k,v in times.items()},
                units="Divide twice_* by two. Positive remaining loss means below the original baseline.",
                timing="Execute through fetch per window. Parent measured separately. No SSH, hashes or verification.",
                requests_generated=False,cache_measured=False)


def verify():
    proof = read(OUT/"manifest.json")
    check(inputs()==proof["inputs"] and set(proof["files"])=={"report.json","measurements.json"} and
          all(digest(OUT/k)==v for k,v in proof["files"].items()),"Changed archive")
    obj = report()
    check(obj==read(OUT/"report.json"),"Different report")
    return obj


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    parent = decline.execute(RANK,{},w["asof"]+"T00:00:00Z",tenant,scope)
    if tool==RANK:
        return parent
    verify()
    rank = parent["first"]
    expected, = [r for r in read(OUT/"measurements.json")["windows"] if r["span"]==w]
    check(rank==archive()[list(WINDOWS).index(w["week_start"])][1],"Unexpected historical IDs")
    p = plan([[w,rank,[tool]]],False)
    live, = remote(WORKER,p)
    q = live["tools"][tool]
    check(live["span"]==w and live["days"]==list(p["views"]) and live["config"]==expected["config"]
          and live["duckdb"]==expected["duckdb"] and q["rows"]==expected["tools"][tool]["reference"],
          "Unexpected historical comparison")
    reconcile(w,rank,tool,q["rows"])
    return dict(parent,second=q["rows"],second_ns=q["ns"],sql_calls=parent["sql_calls"]+1,
                parent_asof=w["asof"],detail_asof=w["detail_asof" if tool==NEXT else "asof"],
                detail_days=live["days"])


if __name__=="__main__":
    data = report()
    write(OUT/"report.json",data)
    write(OUT/"manifest.json",dict(inputs=inputs(),files={k:digest(OUT/k) for k in ("report.json","measurements.json")}))
    print({k:v for k,v in verify().items() if k in ("ns","hourly","recovery")})
