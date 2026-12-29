"""Ask for sustained declines and reconcile them with client-specific losses."""
from datetime import datetime,date
from statistics import median
from expanded.wiki import _instant
from affinity.workflows import RULES
from briefing.decline_run import (span,ROOT,HERE,RESULTS,WORKER,SQL,OLD,OUT,DAYS,DAY,source,
                                 remote,write,read,payload,digest,sig)
from briefing.decline_worker import DETAIL,RANK,WEB,check,envelope,certify

SCOPE = "web_page_ids"
TOOLS = (RANK,DETAIL)
COLUMNS = {RANK:"page_id twice_baseline recent twice_loss down_days".split(),
           DETAIL:"position page_id channel observed_history observed_recent twice_baseline recent twice_loss".split()}


def text(tool,params,at,tenant,scope=SCOPE):
    check(type(params) is dict and not params and scope==SCOPE and tool in TOOLS,"Unexpected traffic arguments")
    when = _instant(at)
    if not any(t==tenant and d=="wiki" and datetime.fromisoformat(a)<=when<datetime.fromisoformat(b)
               for t,d,a,b in RULES):
        raise PermissionError("Inactive wiki scope")
    w = span(when.date())
    begin,end = date.fromisoformat(w["stop"])-7*DAY,date.fromisoformat(w["stop"])-DAY
    zh = (f"复核英文维基百科 {begin} 至 {end}（UTC）一周的访问回落。合计桌面与移动网页访问，"
          f"只统计从 {w['start']} 到 {end} 每日都有网页记录的正日志页号。以此前四周相同星期几访问量"
          "的中位数为每日基线，七天基线相加。只列周总量低于基线且至少五天低于各自基线的页号，"
          "按周减少量降序、同分按页号升序取前 20。列页号、周基线、当周访问量、减少量和下降天数。")
    en = (f"Review English Wikipedia traffic declines for {begin} through {end} UTC. Combine desktop and mobile web. "
          f"Require at least one web record daily from {w['start']} through {end} per positive logged ID. "
          "For each weekday take the median over the preceding four matching weekdays. Sum these daily baselines. "
          "For IDs below baseline both in the week total and on at least five days, show the top 20 by weekly loss "
          "descending, then ID ascending. Give ID, weekly baseline, current views, loss and days down.")
    if tool==DETAIL:
        zh += ("再按榜单顺序分桌面、移动网页核对减少量。对每个星期几，按两端合计访问量升序、同值按日期升序，"
               "取中间两天，分别用各端在这两天的均值形成基线。列各端有记录的基线日数和当周日数，"
               "14 个基线日或当周 7 日不齐时相应总量留空，只有两侧齐全才列减少量，负值保留。")
        en += (" In rank order break down the loss by desktop then mobile web. For each weekday sort the four dates "
               "by combined views then date ascending. Use the same two middle dates for both channels and average "
               "their counts. Give observed baseline and current day counts by channel. Leave each total blank unless "
               "all 14 selected dates or all 7 current days respectively are present. Show signed loss only with both totals.")
    return dict(zh=zh,en=en)


def inputs():
    p = payload("both")
    known = read(OLD)["inputs"]
    files = [HERE/"decline.py",HERE/"decline_run.py",WORKER,*SQL.values(),OLD,
             ROOT/"seasonal/peak_run.py",ROOT/"seasonal/weekday_run.py",ROOT/"longscan/site_run.py",
             ROOT/"affinity/workflows.py",ROOT/"expanded/wiki.py",RESULTS/"priorHistory01.json",
             RESULTS/"filing_business_v1.json",*(source(k) for k in p["views"] if k not in known)]
    return {f.relative_to(ROOT).as_posix():digest(f) for f in files}


def reconcile(rank,channels):
    check(len(channels)==2*len(rank),"Missing channel row")
    complete = opposite = 0
    for j,(page,base,recent,loss,count) in enumerate(rank):
        check(page>0 and 5<=count<=7 and 0<loss==base-2*recent and recent>=0,"Rank values")
        values = channels[2*j:2*j+2]
        for row,channel in zip(values,WEB):
            i,p,k,m,n,a,b,c = row
            check((i,p,k)==(j+1,page,channel) and 0<=m<=14 and 0<=n<=7,"Order")
            check((a is None)==(m<14) and (b is None)==(n<7),"Missing days")
            check(c==(None if m<14 or n<7 else a-2*b),"Missing or incorrect difference")
        if all(r[-1] is not None for r in values):
            check([sum(r[j] for r in values) for j in (5,6,7)]==[base,recent,loss],"Channel sum")
            complete+=1
            opposite+=min(r[-1] for r in values)<0
    return complete,opposite


def verify():
    p = payload("both")
    direct,ref = [read(OUT/f) for f in ("measurements.json","reference.json")]
    for obj,plan in ((direct,p),(ref,payload("verify"))):
        check(obj["host"]=="gpu04" and all(obj[k]==v for k,v in sig(plan).items()),"Capture changed")
    ids = set()
    times = {t:[] for t in TOOLS}
    measured = []
    for w,r,b in zip(p["spans"],direct["windows"],ref["windows"],strict=True):
        check(w==r["span"]==b["span"] and r["duckdb"]==b["duckdb"] and r["config"]==b["config"],"Clock or engine")
        rank,channels = [r["tools"][k]["rows"] for k in TOOLS]
        proof,other = r["proof"],b["reference"]
        check(rank==other["rank"] and channels==other["detail"] and len(rank)==len({i[0] for i in rank})==20,
              "Independent computation differs")
        check(rank==sorted(rank,key=lambda x:(-x[3],x[0])) and certify(rank,proof["upper"]),"Rank boundary")
        cap = envelope(other["bounds"])
        check(cap==other["upper_twice"] and (cap is None or cap<rank[-1][3]),"Independent cutoff")
        complete,opposite = reconcile(rank,channels)
        ids.update(r[0] for r in rank)
        for k in TOOLS:
            check(r["tools"][k]["ns"]>0,"Missing timing")
            times[k].append(r["tools"][k]["ns"])
        measured.append(dict(**w,complete=complete,opposite=opposite,calls=1+len(proof["limits"])))
    check(len(p["views"])==63 and len(measured)==5,"Missing windows")
    return dict(coverage=[span(day) for day in DAYS],windows=measured,views=p["views"],columns=COLUMNS,
                distinct_ids=len(ids),source_rows=sum(v["rows"] for v in p["views"].values()),
                complete=sum(x["complete"] for x in measured),opposite=sum(x["opposite"] for x in measured),
                business_calls=sum(x["calls"] for x in measured),tables_verified=10,
                ns={k:dict(median=median(v),values=v) for k,v in times.items()},
                timing="Execute through fetch, one observation per window. Parallel CPU activity. No SSH or validation time.",
                units="For exact half-view increments divide twice_* by 2. Positive loss means fewer observed web views.",
                requests_generated=False,cache_measured=False)


def execute(tool,params,at,tenant,scope=SCOPE):
    text(tool,params,at,tenant,scope)
    manifest = read(OUT/"manifest.json")
    check(manifest["inputs"]==inputs() and manifest["files"]["reference.json"]==digest(OUT/"reference.json"),
          "Reference changed")
    p = payload("both" if tool==DETAIL else "rank",_instant(at).date())
    observed, = remote(WORKER,p)
    w, = p["spans"]
    ref, = [x for x in read(OUT/"reference.json")["windows"] if x["span"]["start"]==w["start"]]
    rank = observed["tools"][RANK]
    child = observed["tools"].get(DETAIL)
    check(w==observed["span"] and observed["duckdb"]==ref["duckdb"] and set(observed["tools"])=={tool,RANK}
          and rank["rows"]==ref["reference"]["rank"],"Parent mismatch")
    if child:
        check(child["rows"]==ref["reference"]["detail"],"Unexpected channel detail")
        reconcile(rank["rows"],child["rows"])
    return dict(first=rank["rows"],second=child["rows"] if child else [],
                first_ns=rank["ns"],second_ns=child["ns"] if child else None,
                snapshot=f"weekly/{scope}/{w['start']}/{w['stop']}",verified=True,status="verified",
                sql_calls=len(observed["proof"]["limits"])+int(bool(child)))


if __name__=="__main__":
    report = verify()
    write(OUT/"report.json",report)
    files = {k:digest(OUT/k) for k in ("report.json","measurements.json","reference.json")}
    write(OUT/"manifest.json",dict(inputs=inputs(),files=files))
    print({k:v for k,v in report.items() if k in ("distinct_ids","source_rows","complete","opposite","business_calls","ns")})
