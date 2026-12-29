"""Authorized requests and exact comparisons against both earlier releases."""
from statistics import median
from expanded.wiki import _instant
from followup.decline_worker import COLUMNS,CONFIG
from followup.decline_run import (prior,CHANNEL,FORTNIGHT,DAYS,check,
                                  OUT,ROOT,HERE,SQL,WORKER,RANK,SCOPE,window,jobs,keys,read,write,
                                  digest,remote,signed,payload)

TOOLS = tuple(DAYS)


def bindings(tool,params,at,tenant,scope=SCOPE):
    check(tool in TOOLS,"Unsupported question")
    parent = prior.bindings(RANK,params,at,tenant,scope)
    w = window(parent["week_start"],tool)
    check(str(_instant(at).date())>=w["due"],"Incomplete publication window")
    return w


def text(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    msg = prior.text(RANK,params,at,tenant,scope)
    if tool==CHANNEL:
        msg["zh"] += ("保持榜单原序，比较入榜周和紧接的一周，分别列桌面、移动网页两端相对上周的变化及原基线减次周的差额。"
                      "每个星期几按两端合计日量升序、同值按日期升序，用中间两天各端均值计算基线。列三段观测天数及各端"
                      "基线、入榜周和次周总量。基线选中日或两个周分别不足 14、7、7 天时该段留空，相关差额也留空。")
        msg["en"] += (" In rank order compare the ranked week with the immediately following week by desktop then mobile web. "
                      "For each weekday sort the four dates by combined views then date ascending. Average each channel "
                      "on the middle two dates. Show days observed, original baseline, both weekly totals, change "
                      "and baseline minus following week. Require 14, 7 and 7 observed days respectively. "
                      "Leave incomplete totals and affected differences blank.")
    else:
        msg["zh"] += ("保持名单、顺序和原基线，复盘紧接的两个完整自然周。列原七个每日基线、后十四日逐日访问量、"
                      "两周各自观测天数、总量与原周基线减该周的差额。计算含入榜周在内三周的累计净缺口，"
                      "即三倍原周基线减三周总量，保留负数。另列后十四日达到对应日基线的天数及截至期末连续达标天数。"
                      "缺测留空，七日齐全才报各周总量和差额，十四日齐全才报累计缺口和达标天数。")
        msg["en"] += (" Keep the original ranking and baselines. Review the next two full calendar weeks. Show the seven "
                      "original daily baselines, fourteen daily totals, days observed per week, both weekly totals and "
                      "their signed shortfalls against the original weekly baseline. Give three times that baseline "
                      "minus the total for the ranked week and both following weeks. Count days in the fortnight at or "
                      "above their matched baselines and the length of the qualifying run ending on the last day. "
                      "Leave missing days blank. Require seven days per weekly result and all fourteen for cumulative "
                      "shortfall and day counts against baseline.")
    return msg


def inputs():
    files = [HERE/"decline.py",HERE/"decline_run.py",WORKER,*SQL.values(),
             *(prior.OUT/k for k in ("manifest.json","report.json","measurements.json"))]
    return {**prior.inputs(),**{f.relative_to(ROOT).as_posix():digest(f) for f in files}}


def check_rows(w,goal,rank,obs):
    i = list(prior.WINDOWS).index(w["week_start"])
    prev = read(prior.OUT/"measurements.json")["windows"][i]["tools"][prior.NEXT]["rows"]
    original = read(prior.decline.OUT/"measurements.json")["windows"][i]["tools"][prior.decline.DETAIL]["rows"]
    check(obs["config"]==CONFIG and obs["span"]==w and obs["days"]==keys(w,goal)
          and set(obs["tools"])=={goal} and len(rank)==len(prev)==20,"Clock or inputs")
    detail = obs["tools"][goal]
    rows = detail["rows"]
    check(detail["ns"]>0 and len(rows)==len(rank)*(2 if goal==CHANNEL else 1)
          and all(len(r)==len(COLUMNS[goal]) for r in rows),"Projection")
    for j,(p,old) in enumerate(zip(rank,prev,strict=True)):
        check(old[:2]==[j+1,p[0]] and old[3:5]==p[1:3],"Original IDs")
        if goal==CHANNEL:
            pair = rows[2*j:2*j+2]
            for idx,r in enumerate(pair,2*j):
                o = original[idx]
                check(r[:5]==o[:5] and r[6:8]==o[5:7] and (r[5]==7)==(r[8] is not None),
                      "Channel alignment")
            if all(r[9] is not None and r[10] is not None for r in pair):
                check([sum(r[k] for r in pair) for k in range(6,11)]==old[3:8],"Combined sum")
        else:
            r = rows[j]
            check(r[:2]==old[:2] and r[2:5]==[old[3],old[4],old[2]]
                  and r[6]==old[5] and r[8]==old[7] and r[13][:7]==old[-1]
                  and sum(r[14])==r[2] and len(r[14])==7 and len(r[13])==14,"Week-one alignment")
            if r[10] is not None:
                check(r[10]==p[3]+r[8]+r[9] and 0<=r[12]<=r[11]<=14,"Net balance")
    return rows


def channel_counts(groups):
    pairs = [rows[j:j+2] for rows in groups for j in range(0,len(rows),2)]
    ok = [(a,b) for a,b in pairs if all(r[9] is not None and r[10] is not None for r in (a,b))]
    rising = [(a,b) for a,b in ok if a[9]+b[9]>0]
    return dict(positions=len(pairs),distinct_ids=len({a[1] for a,b in pairs}),complete=len(ok),
                opposite=sum(a[9]*b[9]<0 for a,b in ok),rising=len(rising),
                rising_one_falls=sum(min(a[9],b[9])<0 for a,b in rising),
                combined_at_base_one_below=sum(a[10]+b[10]<=0<max(a[10],b[10]) for a,b in ok),
                endpoints_on_different_sides=sum(min(a[10],b[10])<=0<max(a[10],b[10]) for a,b in ok))


def two_week_counts(groups):
    rows = [r for g in groups for r in g]
    ok = [r for r in rows if r[10] is not None]
    return dict(positions=len(rows),distinct_ids=len({r[1] for r in rows}),complete=len(ok),
                week1_at_base=sum(r[8]<=0 for r in ok),week2_at_base=sum(r[9]<=0 for r in ok),
                both_at_base=sum(max(r[8],r[9])<=0 for r in ok),
                first_only=sum(r[8]<=0<r[9] for r in ok),
                second_only=sum(r[9]<=0<r[8] for r in ok),
                neither=sum(min(r[8],r[9])>0 for r in ok),
                second_at_base_net_gap=sum(r[9]<=0<r[10] for r in ok),
                week2_at_base_last_day_below=sum(r[9]<=0 and r[12]==0 for r in ok),
                three_week_net_gap=sum(r[10]>0 for r in ok),
                week2_below_but_higher=sum(r[9]>0 and r[7]>r[6] for r in ok))


def report():
    prior.verify()
    obj = read(OUT/"measurements.json")
    items = jobs()
    p = payload(items,True)
    check(obj["host"]=="gpu04" and all(obj[k]==v for k,v in signed(p).items()),"Capture pins")
    times,groups = ({k:[] for k in TOOLS} for _ in range(2))
    output = []
    funcs = {CHANNEL:channel_counts,FORTNIGHT:two_week_counts}
    for (w,t,rank),obs in zip(items,obj["windows"],strict=True):
        rows = check_rows(w,t,rank,obs)
        detail = obs["tools"][t]
        check(rows==detail["reference"],"Reference")
        times[t].append(detail["ns"])
        groups[t].append(rows)
        output.append(dict(**w,tool=t,summary=funcs[t]([rows])))
    check([len(groups[t]) for t in TOOLS]==[4,3] and len(p["views"])==63,"Calendar")
    return dict(windows=output,columns=COLUMNS,views=p["views"],summary={t:funcs[t](groups[t]) for t in TOOLS},
                ns={k:dict(median=median(v),values=v) for k,v in times.items()},
                timing="Execute through fetch for follow-up alone, with verified prior rankings. One observation per window.",
                units="Divide twice_* by two. A positive gap is below the original four-week weekday baseline.",
                requests_generated=False,cache_measured=False)


def verify():
    proof = read(OUT/"manifest.json")
    check(inputs()==proof["inputs"] and set(proof["files"])=={"report.json","measurements.json"} and
          all(digest(OUT/k)==v for k,v in proof["files"].items()),"Changed evidence")
    obj = report()
    check(obj==read(OUT/"report.json"),"Changed comparison")
    return obj


def execute(tool,params,at,tenant,scope=SCOPE):
    w = bindings(tool,params,at,tenant,scope)
    verify()
    parent = prior.execute(RANK,params,at,tenant,scope)
    rank = parent["first"]
    check(parent["verified"] and rank==prior.archive()[list(prior.WINDOWS).index(params["week_start"])][1],
          "Different prior ranking")
    expected, = [item for item in read(OUT/"measurements.json")["windows"] if item["span"]==w and tool in item["tools"]]
    p = payload([[w,tool,rank]],False)
    live, = remote(WORKER,p)
    rows = check_rows(w,tool,rank,live)
    check(live["duckdb"]==expected["duckdb"] and rows==expected["tools"][tool]["reference"],"Changed results")
    return dict(parent,second=rows,second_ns=live["tools"][tool]["ns"],sql_calls=parent["sql_calls"]+1,
                parent_asof=w["asof"],detail_asof=w["due"],detail_days=live["days"],detail_partitions=p["views"])


if __name__=="__main__":
    result = report()
    write(OUT/"report.json",result)
    write(OUT/"manifest.json",dict(inputs=inputs(),files={k:digest(OUT/k) for k in ("report.json","measurements.json")}))
    print(verify()["summary"],result["ns"])
