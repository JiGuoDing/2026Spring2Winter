"""One deterministic extension of the same session clock. No replay is read."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import random
from expanded import generate as previous, wiki
from expanded.generate import PUBLIC,CAT,HISTORY,RESULTS,first,canon,digest,lines,load_lines,save
from live import language,finance
from live.backend import profile,ADDED

HERE=Path(__file__).resolve().parent
OUT=RESULTS/"live_feb_v3"
SOURCE=RESULTS/"live_sources"
PATHS={**first.PATHS,**language.BRIEFS}
# Two-table deliverables are selected from a desk's reporting duties,
# independent of hits, results, latency and future conversation turns.
DUTIES={
    "traffic_brief":["rolling/rank_turnover","rolling/paired_rises","rolling/growth_streak"],
    "outreach_brief":["audience/half_reach","audience/leader_impact","audience/share_gains"],
    "editing_brief":["edit_days","repeat_edits","rolling/edit_clusters"],
    "coverage_brief":["extended/daily_coverage","extended/unmatched_runs","extended/edited_missing"],
    "topics_brief":["category_counts","extended/singleton_categories","extended/category_overlap"]
}
OPTIONS=dict(seed=20250203,eligible=DUTIES,regular_editor=0.35,brief_for_reporter=0.65,
             brief_for_others=0.22,extension_probability=0.23,issuer_or_pair_probability=0.38,
             preferred_counterparty=0.65)
ELIGIBLE={q:brief for brief,names in DUTIES.items() for q in names}
COMPANY_TASKS={"filings/latest_report","filings/asset_changes","filings/asset_brief",
               "filings/question_versions","filings/current_share"}
NAMES={**previous.scopes.WIKI,"all":(None,"原观察清单的 12,596 页","the original 12,596-page watchlist"),
       ADDED:(None,"扩展清单的 50,000 页","the additional 50,000-page watchlist")}
RULES={
    "zh":"时间均为 UTC。请求先核当时权限。页面成员在期初固定，组内按期初页号和标题精确匹配，不追随改名。分类和链接取到达时可见的显式源文关系，组外目标不作为组内页面，源文缺失不沿用旧关系。分组只列实际出现的组合，除非明确要求补齐。日窗截至当日减两天（含）。窗口内对比要求的可比页面须每天有访问观测，访问增量为后期减前期，按页号升序破同分。引注按显式 ref 起始标记计次。财报期初清单固定，接收后下一零时可见，按期末判定最新。更正待核时暂停使用金额。营运资本为流动资产减流动负债，缺项不排名。题库为静态引用。所有排名最多返回指定条数，未知保留。",
    "en":"UTC. Check rights at arrival. Lists are fixed at opening. Match opening page IDs and titles without following renames. Read explicit source relationships at arrival, without carrying over unknowns. Outside targets are external. Show observed groups unless a full grid is requested. Windows include the day two days before arrival as their last day. Comparable pages need daily observations. Growth is later minus earlier. Break ties by ascending page ID. Count explicit opening ref tags. Filings become visible at the midnight following receipt. Latest means latest period end. Withhold amounts under amendment review. Working capital is current assets minus current liabilities, excluding incomplete facts from rankings. The question bank is static. Rankings return at most the requested number of rows. Preserve unknowns."
}

def rng(key):
    return random.Random(str(OPTIONS["seed"])+"/"+key)

def params_for(r,tool):
    keys=CAT[tool]["inputs"].keys()-{"clock","tenant","start","stop","split"}
    if "start" in CAT[tool]["inputs"]: keys.add("width_days")
    return {k:r["params"][k] for k in sorted(keys)}

def prefix(r):
    zh=r["language"]=="zh"
    o=r["object"]
    if r["scope"]=="filings":
        return ("请按当前可见资料查询"+finance.PORTFOLIOS[o]+"。" if zh
                else "Use the filings currently visible for "+finance.EN_COMPANIES[o]+". ")
    name=NAMES[o][1 if zh else 2]
    if zh: return "只看"+name+("，以提问日零时为准。" if r["mode"]=="daily" else "，按提问时可见的数据。")
    return "Consider "+name+(" as of today's UTC midnight. " if r["mode"]=="daily" else " as of now. ")

def plan(old):
    holdings=[name for name,k in finance.KINDS.items() if k!="group"]
    users={}
    seen={}
    for orig in old:
        r=dict(orig,params=orig["params"].copy())
        uid=r["user"]
        if uid not in users:
            u=rng(uid)
            users[uid]=dict(reporter=u.random()<OPTIONS["regular_editor"],
                preference=u.choice(holdings) if r["scope"]=="filings" else None)
        u=users[uid]
        d=rng(r["id"])
        if r["parent"]:
            p=seen[r["parent"]]
            r.update(object=p["object"],object_reason="parent")
            if r["action"]=="resend":
                for k in ("intent","steps","params","text","mode","topic","deliverable"):
                    r[k]=p[k]
                seen[r["id"]]=r
                continue
        elif r["action"]=="independent":
            if r["scope"]=="wiki":
                chance=OPTIONS["brief_for_reporter" if u["reporter"] else "brief_for_others"]
                if r["intent"] in ELIGIBLE and d.random()<chance:
                    intent=ELIGIBLE[r["intent"]]
                    r.update(intent=intent,steps=PATHS[intent],
                        params={k:r["params"][k] if k in r["params"] else d.choice(v)
                                for k,v in language._SLOTS[intent].items()})
                # All roots that could lead to a source-citation follow-up
                # keep the original full-evidence population, irrespective of children.
                if (r["intent"] not in first.FOLLOW and r["object_reason"]!="calendar"
                    and all(wiki.profile(t)=="daily" for t in r["steps"])
                    and d.random()<OPTIONS["extension_probability"]):
                    r.update(object=ADDED,object_reason="wider_monitoring")
            elif r["intent"] in COMPANY_TASKS and r["object_reason"]!="calendar" and d.random()<OPTIONS["issuer_or_pair_probability"]:
                focus=u["preference"] if d.random()<OPTIONS["preferred_counterparty"] else d.choice(holdings)
                r.update(object=focus,object_reason=finance.KINDS[focus])
        r.update(mode=profile(r["steps"][0]),deliverable="two_tables" if len(r["steps"])==2 else "single")
        r["text"]=prefix(r)+language.render(r["intent"],r["params"],r["language"],d.randrange(2),r["action"]=="follow_current")
        seen[r["id"]]=r
    return users,list(seen.values())

def validate(rows,old):
    seen={}
    for r,initial in zip(rows,old,strict=True):
        if any(r[k]!=initial[k] for k in (*PUBLIC[:-1],"action","scope")) or r["id"] in seen:
            raise ValueError("clock or identities drifted")
        steps=PATHS.get(r["intent"],[r["intent"]])
        if r["steps"]!=steps or len(steps)!=len(set(steps)): raise ValueError("bad plan")
        for tool in steps:
            if profile(tool)!=r["mode"] or CAT[tool]["scope"]!=r["scope"]: raise ValueError("mixed context")
            if r["object"]==ADDED and wiki.profile(tool)!="daily": raise ValueError("missing extended facts")
        if set(r["params"])!=set().union(*(params_for(r,t) for t in steps)): raise ValueError("unused slot")
        h=prefix(r)
        if not r["text"].startswith(h) or language.parse(r["text"][len(h):],r["language"])!=(r["intent"],r["params"]):
            raise ValueError("incorrect question")
        if r["parent"]:
            p=seen[r["parent"]]
            if p["at"]>=r["at"] or p["object"]!=r["object"] or p["session"]!=r["session"]: raise ValueError("bad context")
            if r["action"]=="resend" and p["text"]!=r["text"]: raise ValueError("retry changed")
            if r["action"]=="follow_current" and (first.FOLLOW[p["intent"]]!=r["intent"] or
                     not p["params"].items()<=r["params"].items()): raise ValueError("invalid follow-up")
        seen[r["id"]]=r

def objects():
    groups=json.loads((previous.OUT/"objects.json").read_bytes())["wiki"]
    meta=json.loads((SOURCE/"objects_manifest.json").read_bytes())
    p=SOURCE/"objects_pages.parquet"
    if digest(p)!=meta["tables"]["pages"]["sha256"]: raise ValueError("unsigned roster")
    with wiki.duckdb.connect(":memory:",config={"threads":1}) as c:
        ids=[i for i, in c.execute("SELECT page_id FROM read_parquet(?) ORDER BY page_id",[str(p)]).fetchall()]
    if len(ids)!=len(set(ids)) or len(ids)!=50000 or set(ids)&set(groups["all"]): raise ValueError("overlap")
    groups[ADDED]=ids
    return dict(wiki=groups,filings=finance.FIN["groups"],wiki_rules=NAMES,company_rules=finance.PORTFOLIOS)

def build(out=OUT):
    old=previous.frozen()
    users,rows=plan(old)
    validate(rows,old)
    groups=objects()
    out.mkdir(exist_ok=True,parents=True)
    save(out/"policy.json",dict(settings=OPTIONS,glossary=RULES,
         origin="Constructed tasks and arrivals. Historical observations. Human review pending.",
         profiles={t:profile(t) for t in CAT},workflows=PATHS))
    save(out/"users.json",users)
    save(out/"objects.json",groups)
    lines(out/"requests.jsonl.gz",[{k:r[k] for k in PUBLIC} for r in rows])
    lines(out/"bindings.jsonl.gz",[{k:v for k,v in r.items() if k=="id" or k not in PUBLIC} for r in rows])
    sources=[Path(__file__),HERE/"language.py",HERE/"language_briefs.py",previous.OUT/"manifest.json",
             HERE/"backend.py",HERE/"graph.py",HERE/"finance.py",SOURCE/"finance.json",SOURCE/"objects_manifest.json",
             HISTORY/"business/catalog/catalog.json",HISTORY/"expanded/wiki.py",HISTORY/"expanded/generate.py"]
    files=["requests.jsonl.gz","bindings.jsonl.gz","objects.json","users.json","policy.json"]
    m=dict(count=len(rows),input_sha256={p.relative_to(HISTORY).as_posix():digest(p) for p in sources},
           files={f:digest(out/f) for f in files},monthly_sha256=sha256(canon(rows).encode()).hexdigest(),
           intent=Counter(r["intent"] for r in rows),mode=Counter(r["mode"] for r in rows),
           origin=Counter(r["object_reason"] for r in rows))
    save(out/"manifest.json",m)
    return m

def frozen(out=OUT):
    m=json.loads((out/"manifest.json").read_bytes())
    for base,files in [(HISTORY,m["input_sha256"]),(out,m["files"])]:
        for name,h in files.items():
            if digest(base/name)!=h: raise ValueError("changed "+name)
    rows=load_lines(out/"requests.jsonl.gz")
    for r,b in zip(rows,load_lines(out/"bindings.jsonl.gz"),strict=True):
        if r["id"]!=b["id"] or r.keys()&b.keys()!={"id"}: raise ValueError("binding mismatch")
        r.update(b)
    validate(rows,previous.frozen())
    if len(rows)!=m["count"] or sha256(canon(rows).encode()).hexdigest()!=m["monthly_sha256"]: raise ValueError("ordering")
    return rows

if __name__=="__main__":
    print(build()["mode"])
