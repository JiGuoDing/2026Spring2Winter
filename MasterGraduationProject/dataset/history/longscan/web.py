"""Full web reports: two full UTC weeks, latest week available at D+2."""
import argparse
from datetime import datetime,date
import json
from hashlib import sha256
from pathlib import Path
from statistics import median

from longscan.site_run import HERE,ROOT,RESULTS,OUT,DAY,DAYS,span,remote,config,capture,digest
from longscan.site_worker import WEB,CHANNEL,EDIT,check
from longscan.site_reference import certify

SCOPE = "web_page_ids"
COLUMNS = {
    WEB:"page_id prior_visits recent_visits increase up_days".split(),
    CHANNEL:"position page_id channel observed_days prior_visits recent_visits change_if_complete".split(),
    EDIT:"position page_id prior_revisions recent_revisions recent_edit_days last_recent_utc".split(),
}
AUX = {"reference.json":"site_reference.py","compact.json":"weekly_plan.py"}


def read(path):
    return json.loads(path.read_bytes())


def write(path,obj):
    data = (json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True)+"\n").encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(data)
    check(path.read_bytes()==data,"Existing receipt differs: "+path.name)


def text(tool,params,at,tenant,scope=SCOPE):
    from affinity.workflows import RULES
    from expanded.wiki import _instant
    check(tool in COLUMNS and scope==SCOPE and type(params) is dict and not params,
          "Expected the full web scope with no supplied results")
    clock = _instant(at)
    if not any(t==tenant and d=="wiki" and datetime.fromisoformat(a)<=clock<datetime.fromisoformat(b)
               for t,d,a,b in RULES):
        raise PermissionError("Inactive wiki scope")
    w = span(clock.date())
    lo,hi = w["start"],date.fromisoformat(w["stop"])-DAY
    zh = (f"比较英文维基百科 {lo} 至 {hi} 的两个完整 UTC 自然周。按日志正页号合计桌面网页和移动网页访问量，"
          "不含应用端。要求每天至少有一种网页端有记录，周总量增加且至少五个同星期几的访问量上升。"
          "按净增降序、同分按页号升序列前 20 个页号、前后周访问量、增量与增长日数。")
    en = (f"Compare the two complete UTC weeks from {lo} through {hi} on English Wikipedia. "
          "Sum desktop and mobile web views by positive logged page ID, excluding apps. Require a web record "
          "every day, a net gain and gains on at least five matched weekdays. Show the top 20 IDs, both "
          "weekly totals, net gain and days up. Sort by gain descending and then page ID ascending.")
    if tool==CHANNEL:
        zh += ("按榜单顺序分桌面网页和移动网页列出记录天数与两周各自有记录的访问量合计，"
               "某周完全无记录则留空。仅在该端 14 天记录齐全时计算周增量。")
        en += (" In rank order give observed days and the two observed weekly totals separately for desktop "
               "and mobile web. Leave unobserved weeks blank and report change only for a full 14 days per channel.")
    if tool==EDIT:
        zh += ("按榜单顺序列同页号的主命名空间每周不同修订数、后周修订日数与最后修订时间。"
               "后周无修订时将时间留空。")
        en += (" In rank order give the distinct main-namespace revisions per week for each logged ID, "
               "and the number of editing days and latest edit time in week two. Leave the time blank if none.")
    return dict(zh=zh,en=en)


def verify():
    p = config()
    direct = read(OUT/"measurements.json")
    check(direct["request_sha256"]==sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
          and direct["worker_sha256"]==digest(HERE/"site_worker.py"),"Input drift")
    ref,opt = [read(OUT/name) for name in AUX]
    for item,filename in zip((ref,opt),AUX.values()):
        check(item["worker_sha256"]==digest(HERE/filename),"Changed worker")
    by_tool = {t:[] for t in [*COLUMNS,"direct_growth"]}
    ids = set()
    for w,a,b,u in zip(p["spans"],direct["windows"],ref["windows"],opt["windows"],strict=True):
        check(w==a["span"]==b["span"]==u["span"],"Snapshot mismatch")
        check(b["duckdb"]==u["duckdb"]==direct["duckdb"],"Engine")
        rank = b["rows"][WEB]
        check(rank==u["tools"][WEB]["rows"] and len(rank)==20 and
              certify(rank,b["attempts"][-1]["max_unseen"]),"Rank proof")
        proof = u["proof"]
        check(proof["method"]=="bounded" and proof["tested"]==2049
              and proof["upper"]==b["attempts"][-1]["max_unseen"]<rank[-1][3],"Bound")
        ids.update(r[0] for r in rank)
        for t,cols in COLUMNS.items():
            measured = a["tools"][t]
            check(cols==measured["columns"] and measured["rows"]==b["rows"][t]
                  and len(measured["rows"])==(40 if t==CHANNEL else 20),"Different result: "+t)
            by_tool["direct_growth" if t==WEB else t].append(measured["ns"])
        by_tool[WEB].append(u["tools"][WEB]["ns"])
    check(len(p["spans"])==5 and len(p["views"])==len(direct["days"])==42,"Coverage")
    return dict(coverage=[dict(day=str(d),**span(d)) for d in DAYS],inputs=p["views"],events=p["events"],
                columns=COLUMNS,unique_ids=len(ids),rows_unique_days=sum(d["rows"] for d in direct["days"].values()),
                rows_per_window=[a["rows"] for a in direct["windows"]],
                ns={k:dict(median=median(v),values=v) for k,v in by_tool.items()},
                calls_per_tool=5,verified_tables=15,duplicate_input_days_across_windows=True,
                assignments_to_original_stream=0,cache_measured=False,
                note="Only positive logged IDs, desktop and mobile web. No title resolution or namespace restriction on traffic. Main-namespace revisions only.")


def execute(tool,params,at,tenant,scope=SCOPE):
    """Use live signed archives. Compare to stored independent results only after execution."""
    from expanded.wiki import _instant
    text(tool,params,at,tenant,scope)
    w = span(_instant(at).date())
    p = config()
    p.update(spans=[w],detail=None if tool==WEB else tool)
    result, = remote(HERE/"weekly_plan.py",p)
    check(w==result["span"],"Wrong snapshot")
    ref = read(OUT/"reference.json")
    expected, = [e["rows"] for e in ref["windows"] if e["span"]["start"]==w["start"]]
    observed = result["tools"]
    wanted = {WEB,tool}
    check(set(observed)==wanted and all(observed[t]["rows"]==expected[t] for t in wanted),
          "Unverified live result")
    return dict(first=observed[WEB]["rows"],second=[] if tool==WEB else observed[tool]["rows"],
                sql_calls=len(wanted)+int(result["proof"]["method"]=="direct_fallback"),
                first_ns=observed[WEB]["ns"],second_ns=None if tool==WEB else observed[tool]["ns"],
                snapshot=f"weekly/{scope}/{w['start']}/{w['stop']}",status="verified",verified=True)


def release():
    write(OUT/"report.json",verify())
    paths = [RESULTS/"priorHistory01.json",RESULTS/"febdays540.json",RESULTS/"filing_business_v1.json",
             HERE/"site_run.py",HERE/"site_worker.py",HERE/"web.py",*(HERE/f for f in AUX.values()),
             *sorted((HERE/"sql").glob("web_*.sql")),
             *(ROOT/"private/logs"/f"gpu04_daily_202501{d}.json" for d in range(13,17))]
    inputs = {path.relative_to(ROOT).as_posix():digest(path) for path in paths}
    files = {key:digest(OUT/key) for key in ("report.json","measurements.json",*AUX)}
    write(OUT/"manifest.json",dict(inputs=inputs,files=files))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture",action="store_true",help="Capture missing windows from gpu04 once")
    args = parser.parse_args()
    if args.capture:
        if not (OUT/"measurements.json").exists():
            capture()
        for name,filename in AUX.items():
            if not (OUT/name).exists():
                path = HERE/filename
                rows = remote(path,config())
                check([x["span"] for x in rows]==config()["spans"],"Incomplete run")
                write(OUT/name,dict(worker_sha256=digest(path),windows=rows))
    release()
    print({k:v["median"] for k,v in verify()["ns"].items()})
