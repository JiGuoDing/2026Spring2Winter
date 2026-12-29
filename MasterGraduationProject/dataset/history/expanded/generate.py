"""One request sequence. Reuse the approved clock, never consult a replay."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import random

from unified import generate as first
from unified.generate import CATALOG, HISTORY, RESULTS, PATHS, FOLLOW, canon, digest, lines, load_lines, save
from expanded import language, scopes, wiki
from expanded.sec import PORTFOLIOS

HERE=Path(__file__).resolve().parent
OUT=RESULTS/"expanded_feb_v2"
PUBLIC=("id","session","parent","tenant","user","at","language","text")
CAT=json.loads(CATALOG.read_bytes())["entries"]
FIN=json.loads((HERE/"sec_portfolios.json").read_bytes())
EN_COMPANIES={
    "all":"all tracked companies", "december":"companies with December year-ends",
    "off_cycle":"companies with non-December year-ends",
    "february_release":"companies whose report became available in February",
    "early_release":"companies with reports readable within 50 calendar days of year-end",
    "awaiting_update":"companies with year-ends before 2024"
}
# Each desk has a purpose. These weights are design choices, not fitted user frequencies.
DESKS={
    "audience": ["repeat_leaders","extended/peak_day","extended/leader_edits",
                 "audience/half_reach","audience/leader_edit_lag","audience/leader_impact",
                 "audience/leader_sensitivity","audience/share_gains","rolling/paired_rises",
                 "rolling/rank_turnover","rolling/growth_streak"],
    "monitoring": ["edit_days","repeat_edits","prefix_roots","extended/first_seen",
                   "rolling/edit_clusters","rolling/edit_neighbors","rolling/peak_overlap",
                   "rolling/coverage_flow","extended/daily_coverage","extended/edited_missing",
                   "extended/unmatched_runs"],
    "sources": ["rolling/attention_by_refs","extended/ref_per_size","extended/category_uncited",
                "audience/leader_sources","audience/fragile_categories","audience/leader_peers",
                "relations/leader_link_evidence","relations/topic_visits","relations/topic_edit_concentration"],
    "relationships": ["category_counts","shared_links","extended/category_overlap","extended/link_prefix",
                      "extended/singleton_categories","relations/category_exclusive","relations/edge_reach",
                      "relations/reciprocal_links","relations/shared_targets","relations/two_hop_gap"],
    "revisions": ["versions/revision_changes","versions/citation_changes","extended/byte_changes",
                  "revisions/attention_on_change","revisions/byte_turnover","revisions/citation_transitions",
                  "revisions/direction_matrix","revisions/followup_day","revisions/length_boundary",
                  "revisions/linked_reversals","revisions/longest_revision_gap"]
}
CONFIG=dict(seed=20250202, desks=DESKS, desk_continuity=0.60, rotation=0.80,
            full_watchlist=0.33, common_focus=0.35, usual_scope=0.70, usual_parameters=0.60,
            wiki_focus="Largest smoothed rise in matched views, D-2 vs seven previous days. At least a 25% rise.",
            filing_focus="December reporters on days of an annual filing or amendment becoming readable.",
            opening="2025-02-01T00:00:00Z", profiles={t:wiki.profile(t) if e["scope"]=="wiki" else "filings"
                                                   for t,e in CAT.items()})
GLOSSARY={
 "zh":"范围为期初观察清单内所选分组。页面可同时属于多个分组，分类和链接按期初源文显式标记，标题按期初精确匹配，分组外的页面不算组内关联。日窗统计到基准日的前两天（含），UTC。访问记录按同号同名匹配，缺失不补零，要求两期完整的排名只取逐日均可比的页面。访问增量为后期总量减前期总量。引注只统计源文显式 ref 起始标记，未知保留。财报分组取期初可见最新年报，按期末判最新，接收后下一 UTC 零时可读，待核更正暂停相关金额。营运资本为流动资产减流动负债，缺项不排名。题库为固定参考表。所有排名最多返回指定条数。权限始终按请求到达时核验。",
 "en":"Use the selected subset of the opening watchlist. Categories and links are explicit in opening source. Match opening titles exactly, with links outside the subset external to it. Windows end two UTC days before the reference date inclusive. Views require matching ID and title. Do not fill gaps. Complete-period rankings require observations on every day. View gain is later minus earlier total. Count explicit opening ref tags, preserving unknowns. Group companies using the latest period end visible at opening. Filings become readable at the next UTC midnight after receipt. Withhold amounts under amendment review. Working capital means current assets less current liabilities. Omit incomplete amounts from that ranking. The cited question bank is fixed. Return at most the requested number of rows. Check authorization at arrival."
}

def rng_for(tag):
    return random.Random(str(CONFIG["seed"])+"/"+tag)

def daily_focus(groups, calendar):
    # Aggregate only released traffic, independent of the result lists of any task.
    file=scopes.checked(scopes.DEFAULT_ROOT,"febdays540/traffic.parquet")
    memberships=defaultdict(list)
    for name,ids in groups.items():
        if name!="all":
            for i in ids: memberships[i].append(name)
    totals=defaultdict(Counter)
    with scopes.duckdb.connect(":memory:",config={"threads":1}) as db:
        for page,day,ready,n in db.execute("SELECT page_id,day_utc,ready,visits FROM read_parquet(?)",[file]).fetchall():
            if ready!=datetime.combine(day+timedelta(days=2),datetime.min.time()):
                raise ValueError("unexpected posting clock")
            for group in memberships[page]:
                totals[day][group]+=n
    output={}
    for cal in calendar:
        d=date.fromisoformat(cal["day"])-timedelta(days=2)
        last=totals[d]
        week=sum((totals[d-timedelta(days=i)] for i in range(1,8)),Counter())
        scores={g:round((last[g]+20)/(week[g]/7+20),6) for g in groups if g!="all"}
        leader=max(scores,key=scores.get)
        output[cal["day"]]=dict(through=str(d),wiki=leader if scores[leader]>=1.25 else None,
            filings="december" if cal["notices"] else None,notices=cal["notices"],ratios=scores)
    return output

def scenario(intent):
    return CONFIG["profiles"][PATHS.get(intent,[intent])[0]]

def prefix(domain,obj,mode,lang):
    if domain=="filings":
        return ("只看"+PORTFOLIOS[obj]+"在提问时可见的资料。"
                if lang=="zh" else f"Using the latest filing at opening to group companies, consider {EN_COMPANIES[obj]} as of now. ")
    label=scopes.WIKI[obj][1 if lang=="zh" else 2]
    if lang=="zh":
        clock={"opening":"固定在 2025 年 2 月 1 日零时","daily":"以提问当天零时为准","arrival":"按提问时可见的数据"}[mode]
        return f"只看{label}，{clock}。"
    clock={"opening":"as of 00:00 UTC on 1 February 2025","daily":"as of today's UTC midnight","arrival":"as of now"}[mode]
    return f"Consider {label} {clock}. "

def object_options(domain):
    return [k for k in (scopes.WIKI if domain=="wiki" else PORTFOLIOS) if k!="all"]

def assignment(u):
    rng=rng_for(u["user"])
    return dict(user=u["user"],usual_object=rng.choice(object_options(u["scope"])),
                desk=rng.choice(list(DESKS)) if u["scope"]=="wiki" else u["focus"],
                preset={k:rng.choice(v) for k,v in language._VALUES.items()})

def generate(old,users,events):
    profiles={u["user"]:assignment(u) for u in users}
    seen={}
    for item in old:
        r=dict(item)
        key,lang,domain=r["intent"],r["language"],r["scope"]
        u=profiles[r["user"]]
        draw=rng_for(r["id"])
        if r["parent"]:
            parent=seen[r["parent"]]
            obj,reason=parent["object"],"parent"
            if r["action"]=="resend":
                for k in ("intent","params","steps","text","topic","mode"):
                    r[k]=parent[k]
                key=r["intent"]
        else:
            # Preserve subscriptions and BOTH follow-capable root families whether
            # or not any later question actually references them.
            if domain=="wiki" and r["action"]=="independent" and key not in FOLLOW and draw.random()<CONFIG["rotation"]:
                desk=u["desk"] if draw.random()<CONFIG["desk_continuity"] else draw.choice(list(DESKS))
                key=draw.choice(DESKS[desk])
                r.update(intent=key, topic=desk,steps=[key],
                    params={k:u["preset"][k] if draw.random()<CONFIG["usual_parameters"] else draw.choice(v)
                            for k,v in language._SLOTS[key].items()})
            focus=events[r["at"][:10]][domain]
            if r["action"]=="periodic":
                obj,reason=u["usual_object"],"subscription"
            elif draw.random()<CONFIG["full_watchlist"]:
                obj,reason="all","whole"
            elif focus and draw.random()<CONFIG["common_focus"]:
                obj,reason=focus,"calendar"
            elif draw.random()<CONFIG["usual_scope"]:
                obj,reason=u["usual_object"],"habit"
            else:
                obj,reason=draw.choice(object_options(domain)),"exploration"
            if obj=="off_cycle" and "report_day" in r["params"]:
                # A December 31 same-date comparison needs a December reporting roster.
                obj,reason="december","period_compatibility"
        mode=scenario(key)
        if r["action"]!="resend":
            body=language.render(key,r["params"],lang,draw.randrange(2),r["action"]=="follow_current")
            r["text"]=prefix(domain,obj,mode,lang)+body
        r.update(object=obj,object_reason=reason,mode=mode)
        seen[r["id"]]=r
    return list(profiles.values()),list(seen.values())

def validate(rows,old):
    checked={}
    for r,prior in zip(rows,old,strict=True):
        if any(r[k]!=prior[k] for k in PUBLIC[:-1]+("action","scope")) or r["id"] in checked:
            raise ValueError("arrival, identity or action drift")
        key=r["intent"]
        if r["steps"]!=PATHS.get(key,[key]) or any(CAT[t]["scope"]!=r["scope"] or
                CONFIG["profiles"][t]!=r["mode"] for t in r["steps"]):
            raise ValueError("inconsistent plan")
        pre=prefix(r["scope"],r["object"],r["mode"],r["language"])
        if not r["text"].startswith(pre) or language.parse(r["text"][len(pre):],r["language"])!=(key,r["params"]):
            raise ValueError("request mismatch")
        if r["parent"]:
            p=checked[r["parent"]]
            if r["object"]!=p["object"] or p["at"]>=r["at"] or p["session"]!=r["session"]:
                raise ValueError("incorrect parent")
            if r["action"]=="resend" and r["text"]!=p["text"]:
                raise ValueError("changed resend")
            if r["action"]=="follow_current" and (FOLLOW[p["intent"]]!=key or not p["params"].items()<=r["params"].items()):
                raise ValueError("bad follow-up")
        checked[r["id"]]=r

def build(out=OUT):
    old=first.frozen(month=True)
    users=json.loads((first.OUT/"users.json").read_bytes())
    groups=scopes.roster()
    for members in (groups,FIN["groups"]):
        if len({tuple(v) for v in members.values()})!=len(members):
            raise ValueError("identical object lists")
    events=daily_focus(groups,json.loads((first.OUT/"calendar.json").read_bytes()))
    profiles,rows=generate(old,users,events)
    validate(rows,old)
    out.mkdir(exist_ok=True,parents=True)
    save(out/"objects.json",dict(wiki=groups,filings=FIN["groups"],match=scopes.WIKI,criteria=PORTFOLIOS))
    save(out/"activity.json",events)
    save(out/"users.json",profiles)
    save(out/"policy.json",dict(config=CONFIG,glossary=GLOSSARY,origin="Generated tasks. Real source records. Human review pending."))
    lines(out/"requests.jsonl.gz",[{k:r[k] for k in PUBLIC} for r in rows])
    lines(out/"bindings.jsonl.gz",[{k:v for k,v in r.items() if k=="id" or k not in PUBLIC} for r in rows])
    sources=[Path(__file__),HERE/"scopes.py",HERE/"sec_portfolios.json",CATALOG,*sorted(HERE.glob("language*.py")),
             first.OUT/"manifest.json",first.HERE/"generate.py",first.HERE/"language.py"]
    files=["requests.jsonl.gz","bindings.jsonl.gz","users.json","objects.json","activity.json","policy.json"]
    meta=dict(count=len(rows),input_sha256={p.relative_to(HISTORY).as_posix():digest(p) for p in sources},
        files={k:digest(out/k) for k in files}, monthly_sha256=sha256(canon(rows).encode()).hexdigest(),
        intents=Counter(x["intent"] for x in rows),profiles=Counter(r["mode"] for r in rows))
    save(out/"manifest.json",meta)
    return meta

def frozen(out=OUT):
    m=json.loads((out/"manifest.json").read_bytes())
    for path,records in ((out,m["files"]),(HISTORY,m["input_sha256"])):
        for name,h in records.items():
            if digest(path/name)!=h: raise ValueError("drift "+name)
    rows=load_lines(out/"requests.jsonl.gz")
    for r,b in zip(rows,load_lines(out/"bindings.jsonl.gz"),strict=True):
        if r["id"]!=b["id"] or r.keys()&b.keys()!={"id"}: raise ValueError("binding mismatch")
        r.update(b)
    validate(rows,first.frozen(month=True))
    if sha256(canon(rows).encode()).hexdigest()!=m["monthly_sha256"]: raise ValueError("changed request order")
    return rows

if __name__=="__main__":
    print(json.dumps(build(),indent=2))
