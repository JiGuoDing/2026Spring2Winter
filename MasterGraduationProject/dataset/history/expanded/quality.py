"""Input and result diagnostics on a single ordered, uncached execution."""
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from expanded.generate import OUT,HERE,HISTORY,first,canon,save,digest,scopes,generate,daily_focus
from expanded.replay import audit,require
from unified.replay import audit as baseline
from unified.generate import pin
from unified.quality import check_pair

INSTRUCTIONS={
 "zh":"请与 policy.json 的口径合读。先用范围内每一页的全部显式分类判断该页是否独占，再按最低成员数筛选参榜分类。分组统计只列实际出现的组合，除非题目要求补齐。未知与零分别保留。时间均按 UTC 解释。日窗的最后一个统计日为基准日减两天，包含当天。财报题库只表示固定题库对可见年报的引用，不表示提问时已经出现的真实用户活动。",
 "en":"Read together with policy.json. Determine exclusivity using all explicit categories of each selected page before applying the minimum membership threshold to the ranked categories. Include observed groups only unless a complete grid is requested. Keep unknown and zero distinct. Times are UTC. The final included day of a window is two days before its reference day. The filing question bank is a fixed reference set, not observed user activity at the request time."
}

def days():
    # All read times are day boundaries, including the rolling notice filter.
    manifest=json.loads((HISTORY/"results/finance_portable_v1.json").read_bytes())
    counts={}
    with scopes.duckdb.connect(":memory:",config={"threads":1}) as db:
        for table in ("filing","amendment"):
            p=HISTORY/f"business/filings/portable_staging/{table}.parquet"
            require(manifest["files"][p.name]["sha256"]==digest(p),"stale visibility ledger")
            count,bad=db.execute("""SELECT count(*),count(*) FILTER(WHERE ready IS NULL
                      OR ready<>date_trunc('day',ready)) FROM read_parquet(?)""",[str(p)]).fetchone()
            require(bad==0,"subdaily notice requires exact timestamps")
            counts[table]=count
    return counts

def gap(a,b):
    return int((datetime.fromisoformat(a)-datetime.fromisoformat(b)).total_seconds())

def quantiles(v):
    if not v: return {}
    v=sorted(v)
    return {name:v[int(p*(len(v)-1))] for name,p in (("min",0),("p50",.5),("p90",.9),("max",1))}

def diversity(rows):
    kinds=Counter(canon([r["intent"],r["params"]]) for r in rows)
    asks=Counter(canon([r["intent"],r["params"],r.get("object","all")]) for r in rows)
    return dict(requests=len(rows),scripts=len({t for r in rows for t in r["steps"]}),
        intents=len({r["intent"] for r in rows}),actions=Counter(r["action"] for r in rows),
        texts=len({r["text"] for r in rows}),intent_params=len(kinds),intent_params_object=len(asks),
        top10_before_objects=sum(n for _,n in kinds.most_common(10)),top10_after_objects=sum(n for _,n in asks.most_common(10)),
        objects=Counter(r["scope"]+"/"+r.get("object","all") for r in rows),
        object_reason=Counter(r.get("object_reason","whole") for r in rows))

def measure(rows,trace):
    # Record only *earlier* permitted calls in the same tenant. Never match by output.
    prior_demand={}
    stable={}
    independent_users=defaultdict(set)
    intents=defaultdict(set)
    changed_by_script=Counter()
    stable_by_script=Counter()
    by=defaultdict(Counter)
    examples={}
    intervals=defaultdict(list)
    for r,record in zip(rows,trace,strict=True):
        require(r["id"]==record["id"],"order")
        for s in record["steps"]:
            if s["status"]=="denied":
                require(s["sql_calls"]==0,"unauthorized execution")
                continue
            t=s["tool"]
            # The old growth_top query reads traffic only, constant within the UTC day.
            mode=r.get("mode","filings" if t.startswith("filings/") else "daily" if t=="growth_top" else "arrival")
            labels=["all",mode,r["scope"]+"_domain"]
            if mode!="opening": labels.append("updating")
            def add(field):
                for label in labels: by[label][field]+=1
            add("calls")
            if s["rows"]: add("nonempty")
            if r["action"]=="independent": add("independent_calls")
            cohort=r.get("object","all")
            demand=(r["tenant"],t,cohort,canon(r["params"]))
            # Bind actual windows. A daily cutoff is sufficient for filings only
            # after verifying that every eligible posting and amendment is at midnight.
            version={"opening":"opening","daily":r["at"][:10],"arrival":s["snapshot"],
                     "filings":s["snapshot"]}[mode]
            bound={k:v for k,v in s["bindings"].items() if k not in ("clock","tenant")}
            key=(demand,version,canon(bound))
            answer=sha256(canon([s["columns"],s["rows"]]).encode()).hexdigest()
            def example(kind,p):
                examples.setdefault(kind,dict(tool=t,object=cohort,tenant=r["tenant"],
                    earlier=p["id"],later=r["id"],earlier_user=p["user"],later_user=r["user"],
                    earlier_at=p["at"],later_at=r["at"],earlier_question=p["text"],later_question=r["text"]))
            if demand in prior_demand:
                prev,h,oldkey=prior_demand[demand]
                add("demand_again")
                if oldkey!=key: add("demand_new_context")
                if h!=answer:
                    add("demand_changed_result")
                    changed_by_script[t]+=1
                    example("changed_"+mode,prev)
                else: add("demand_same_result")
            if key in stable:
                prev,h=stable[key]
                require(answer==h,"changed output in identical context "+r["id"])
                add("same_context")
                if s["rows"]:
                    add("nonempty_repeat")
                    stable_by_script[t]+=1
                    add("via_"+r["action"])
                    dt=gap(r["at"],prev["at"])
                    for label in labels: intervals[label].append(dt)
                    if r["intent"] not in intents[key] or len(intents[key])>1:
                        add("different_intent_available")
                    if r["action"]=="independent" and independent_users[key]-{r["user"]}:
                        add("cross_user_independent")
                        if prev["action"]=="independent" and prev["user"]!=r["user"] and prev["text"]!=r["text"]:
                            example("different_wording_"+mode,prev)
                    if prev["user"]!=r["user"]: add("previous_different_user")
                    if prev["text"]!=r["text"]: add("previous_different_text")
                else:
                    add("empty_repeat")
            if r["action"]=="independent": independent_users[key].add(r["user"])
            intents[key].add(r["intent"])
            prior_demand[demand]=(r,answer,key)
            stable[key]=(r,answer)
    for label,n in by.items():
        require(n["same_context"]==n["nonempty_repeat"]+n["empty_repeat"],"bad counts")
        require(n["demand_again"]==n["demand_same_result"]+n["demand_changed_result"],"bad demand")
        require(n["demand_changed_result"]<=n["demand_new_context"],"context mismatch")
    return dict(counts=dict(by),nonempty_previous_gap_seconds={k:quantiles(v) for k,v in intervals.items()},
                changes=changed_by_script,nonempty_repeats=stable_by_script,examples=examples)

def verify():
    rows,trace,dual=audit("dual")
    same,local,pc=audit("local")
    require(dual["distributed"] and not pc["distributed"] and rows==same and
            dual["ordered_result_sha256"]==pc["ordered_result_sha256"],"different runs")
    check_pair(rows,local,trace)
    old,old_trace=baseline("february_dual")
    events=daily_focus(scopes.roster(),json.loads((first.OUT/"calendar.json").read_bytes()))
    users,regenerated=generate(old,json.loads((first.OUT/"users.json").read_bytes()),events)
    require(regenerated==rows and users==json.loads((OUT/"users.json").read_bytes())
            and events==json.loads((OUT/"activity.json").read_bytes()),"generation drift")
    require(len(dual["calls_by_script"])==65,"missing SQL")
    for x,a,b in zip(rows,trace,old_trace,strict=True):
        require((a["status"]=="denied")== (b["status"]=="denied"),"changed grants")
        require(x["tenant"]!="beta" or x["scope"]!="filings" or
                (x["at"]<"2025-02-22T00:00:00Z")== (a["status"]!="denied"),"expiry")
    ledger=days()
    result=dict(ledger_midnight_rows=ledger,baseline=diversity(old),expanded=diversity(rows),
                before=measure(old,old_trace),after=measure(rows,trace),
                same_clock_and_sessions=True,verified_both=len(rows),ordered_result_sha256=dual["ordered_result_sha256"],
                code=digest(Path(__file__)),signed_sources={
                    p.relative_to(HISTORY).as_posix():digest(p) for p in
                    [OUT/"manifest.json",OUT/"dual/summary.json",OUT/"local/summary.json",
                     first.OUT/"february_dual/summary.json",first.HERE/"quality.py"]})
    save(OUT/"instructions.json",INSTRUCTIONS)
    save(OUT/"quality.json",result)
    return rows,trace,result

def examples(rows,trace,result):
    md=["# 扩充后的统一请求与历史计算结果","","按原顺序展示每种意图首次出现的中文问题，每张表最多展示前三行。缺失值和空集保留。问题和时刻均由规则生成。",""]
    seen=set()
    for r,a in zip(rows,trace,strict=True):
        if r["language"]!="zh" or r["intent"] in seen: continue
        seen.add(r["intent"])
        md.extend(["## "+r["text"],"",f"请求 \x60{r['id']}\x60 于 {r['at']} 到达，租户 {r['tenant']}。",""])
        for s in a["steps"]:
            if s["status"]=="denied":
                md.extend(["访问权限已到期，未执行 SQL。",""])
                continue
            md.extend([f"\x60{s['tool']}\x60 返回 {len(s['rows'])} 行。",""])
            if s["rows"]:
                md+=["| "+" | ".join(s["columns"])+" |","|"+"---|"*len(s["columns"])]
                for v in s["rows"][:3]:
                    md.append("| "+" | ".join("未知" if x is None else str(x).replace("|","\\|") for x in v)+" |")
                md.append("")
        if a["derived"]:
            ids=a["derived"]["new_page_ids"]
            md+=["先筛后排新增页号为 "+"、".join(map(str,ids))+"。" if ids else "先筛后排无新增入榜页面。",""]
    pin(OUT/"examples.md","\n".join(md).encode())

if __name__=="__main__":
    rows,trace,result=verify()
    examples(rows,trace,result)
    print(result["verified_both"],result["after"]["counts"]["all"])
