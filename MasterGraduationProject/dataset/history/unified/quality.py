"""Verify the same stream across environments. Content counts are not cache-hit metrics."""
from collections import Counter
from datetime import datetime
import json
from unified.generate import OUT, CONF, generate, calendar, canon, save, pin, digest
from unified.replay import audit, require


def info(requests, answers):
    templates=Counter(canon([r["intent"],r["params"]]) for r in requests)
    sessions=Counter(r["session"] for r in requests)
    gaps=[]
    by_id={}
    by_day={}
    denials=Counter()
    compare=Counter()
    by_scope=Counter()
    shared_text=set()
    for r,answer in zip(requests,answers,strict=True):
        day=r["at"][:10]
        by_id[r["id"]]=r
        if r["parent"]:
            prior=by_id[r["parent"]]
            gaps.append(int((datetime.fromisoformat(r["at"])-datetime.fromisoformat(prior["at"])).total_seconds()))
        expired = r["tenant"]=="beta" and r["scope"]=="filings" and r["at"]>="2025-02-22T00:00:00Z"
        require(expired==(answer["status"]=="denied"),"wrong authorization outcome")
        if expired:
            denials[r["action"]]+=1
            require(sum(x["sql_calls"] for x in answer["steps"])==0,"unauthorized SQL")
        if r["intent"]=="screen_comparison":
            compare[str(len(answer["derived"]["new_page_ids"]))]+=1
        by_scope[(r["scope"],answer["status"])]+=1
        by_day.setdefault(day,Counter())[answer["status"]]+=1
        shared_text.add(r["text"])
    ordered=sorted(gaps)
    return dict(users=len(set(x["user"] for x in requests)),sessions=len(sessions),
                requests=len(requests),languages=Counter(r["language"] for r in requests),
                actions=Counter(r["action"] for r in requests),distinct_texts=len(shared_text),
                distinct_intent_and_parameters=len(templates),intents=Counter(r["intent"] for r in requests),
                top_ten_intent_and_parameter_count=sum(t[1] for t in templates.most_common(10)),
                interval_seconds=dict(min=min(ordered),median_upper=ordered[len(ordered)//2],max=max(ordered)),
                children_across_midnight=sum(1 for x in requests if x["parent"] and x["session"][:10]!=x["at"][:10]),
                partial_empty=sum(r["status"]=="ok" and any(s["status"]=="empty" for s in r["steps"]) for r in answers),
                screen_comparison_entrant_count=compare,expiry_denials=denials,by_day=by_day,
                outcomes={s:dict((state,n) for (key,state),n in by_scope.items() if key==s) for s in ("wiki","filings")})


def norm(a):
    return dict(a,steps=[{k:v for k,v in s.items() if k not in ("host","sql_ms")} for s in a["steps"]])


def check_pair(rows,results,other):
    require(len(rows)==len(results)==len(other),"count mismatch")
    for req,a,b in zip(rows,results,other):
        require(canon(norm(a))==canon(norm(b)),req["id"])
        host="gpu04" if req["scope"]=="wiki" else "gpu05"
        require(all(s["host"]==host for s in b["steps"]),"misrouted "+req["id"])


def preview(rows, results):
    seen=set()
    text=["# 统一请求及结果摘录","",
          "按到达顺序，每种业务意图展示第一条中文问题，另列首次空集和权限拒绝。表格最多展示三行。完整结果以逐请求轨迹为准。",
          "","截取范围为英文维基观察清单和 20 家公司的年报。问题按业务规则生成，数字来自已核的历史数据。",""]
    for r,a in zip(rows,results,strict=True):
        if r["language"]!="zh":
            continue
        key=r["intent"]
        extra=a["status"] in ("empty","denied") and a["status"] not in seen
        if key in seen and not extra:
            continue
        seen.update([key,a["status"]])
        text.extend(["## "+r["text"],"",f"请求 `{r['id']}` 于 {r['at']} 到达，租户 {r['tenant']}。",""])
        for s in a["steps"]:
            if s["status"]=="denied":
                text.extend(["授权已到期，没有执行查询。",""])
                continue
            text.extend([f"`{s['tool']}` 返回 {len(s['rows'])} 行。",""])
            if s["rows"]:
                text.extend(["| "+" | ".join(s["columns"])+" |","|"+"---|"*len(s["columns"])])
                for row in s["rows"][:3]:
                    text.append("| "+" | ".join("未知" if v is None else str(v) for v in row)+" |")
                text.append("")
        if a["derived"]:
            ids=a["derived"]["new_page_ids"]
            text.extend(["先筛后排新增的页号为 "+ "、".join(map(str,ids))+"。" if ids else "两种口径下没有新增入榜页。",""])
    pin(OUT/"examples.md","\n".join(text).encode())


def verify(full=True):
    rows,answers=audit("february_local")
    prefix,first=audit("first48_dual")
    cfg=json.loads(CONF.read_bytes())
    users, regenerated=generate(cfg,list(calendar(cfg)))
    require(regenerated==rows and prefix==rows[:len(prefix)],"input mismatch")
    ids={u["user"]:u for u in users}
    for r in rows:
        require(all(r[k]==ids[r["user"]][k] for k in ("tenant","scope","language")),"identity drift")
    check_pair(prefix,answers[:len(prefix)],first)
    quality=dict(first48=info(prefix,first),month=info(rows,answers),
                 prefix_identical=len(prefix),frozen_manifest=digest(OUT/"manifest.json"))
    if full:
        second,distributed=audit("february_dual")
        require(second==rows,"monthly requests differ")
        check_pair(rows,answers,distributed)
        check_pair(prefix,first,distributed[:len(first)])
        quality.update(month_identical=len(rows),live_on_both_hosts=True,
                       dual_manifest=digest(OUT/"february_dual/environment.json"))
        save(OUT/"quality.json",quality)
    preview(rows,answers)
    return quality


if __name__=="__main__":
    print(json.dumps(verify(),ensure_ascii=False,indent=2))
