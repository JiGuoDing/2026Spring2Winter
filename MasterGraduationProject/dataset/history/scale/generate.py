"""One ordered February release. Preserve every old request and add new users."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import random
from live import generate as live
from live.generate import HISTORY,RESULTS,PUBLIC,CAT,first,previous,canon,digest,save,lines,load_lines
from chain import generate as ancestor, language as prior_language
from scale import language
from unified.replay import require

HERE=Path(__file__).resolve().parent
OUT=RESULTS/"scale_feb_v5"
SOURCE=RESULTS/"scale_sources"
SETTINGS=dict(seed=20250205,target=50_000,added_users={"alpha":30,"beta":20,"gamma":10},broader_monitoring=0.27,
              depth_for_reporter=.65,depth_other=.36,follow_detail=.55)
BRANCHES={**prior_language.BRANCHES, **language.BRANCHES}
WIDER="cohort"
DAILY_ONLY=("extension","universe",WIDER)
LABEL=("第三批扩展清单的 50,000 页","the third additional 50,000-page watchlist")
def data(p): return json.loads(p.read_bytes())
def rand(tag): return random.Random(str(SETTINGS["seed"])+"/"+tag)

def cohort(wave):
    base=data(first.CONF)
    cfg=dict(base,seed=SETTINGS["seed"]+wave-1,tenants=SETTINGS["added_users"])
    users,rows=first.generate(cfg,data(first.OUT/"calendar.json"))
    def replace(u):
        name,serial=u.split("-")
        return f"{name}-{int(serial)+base['tenants'][name]+wave*cfg['tenants'][name]:03d}"
    for u in users:
        u["user"]=replace(u["user"])
    for r in rows:
        old=r["user"]
        r["user"]=replace(old)
        for k in ("session","id","parent"):
            if r[k]: r[k]=r[k].replace(old,r["user"])
    first.validate(rows,CAT)
    desks,revised=previous.generate(rows,users,data(previous.OUT/"activity.json"))
    previous.validate(revised,rows)
    roles,planned=live.plan(revised)
    live.validate(planned,revised)
    return dict(users=users,desks=desks,roles=roles),planned

def prefix(r):
    if r["object"]!=WIDER: return ancestor.prefix(r)
    return ("只看"+LABEL[0]+"，以提问日零时为准。" if r["language"]=="zh" else
            "Consider "+LABEL[1]+" as of today's UTC midnight. ")

def opening(r):
    if r["action"]!="follow_current": return ""
    return ("沿用上次的排名条件，按现在可见的数据重新取榜。" if r["language"]=="zh"
            else "Keep the earlier ranking settings and refresh the list as of now. ")

def plan_wave(wave):
    members,rr=cohort(wave)
    seen={}
    for r in rr:
        uid=r["user"]
        rng=rand(r["id"])
        source=r["intent"]
        deep=False
        parent=seen.get(r["parent"])
        if parent:
            r.update(object=parent["object"],object_reason="parent")
            if r["action"]=="resend":
                for k in ("intent","text","params","steps","mode","topic","deliverable"): r[k]=parent[k]
                seen[r["id"]]=r
                continue
            source=parent["steps"][0]
            deep=(r["object"] in DAILY_ONLY or rng.random()<SETTINGS["follow_detail"])
            if deep: r.update(params=dict(parent["params"]),mode=parent["mode"])
        elif r["action"]=="independent":
            if (r["scope"]=="wiki" and r["object_reason"]!="calendar" and
                all(live.wiki.profile(t)=="daily" for t in r["steps"]) and
                rng.random()<SETTINGS["broader_monitoring"]):
                r.update(object=rng.choice(("universe",WIDER)),object_reason="broader_monitoring")
            if source in first.FOLLOW:
                role=members["roles"][uid]["reporter"]
                deep=rng.random()<SETTINGS["depth_for_reporter" if role else "depth_other"]
        if deep:
            options=[k for k,path in BRANCHES.items() if path[0]==source and (not parent or parent["intent"]!=k)]
            intent=rng.choice(options)
            r.update(intent=intent,steps=BRANCHES[intent],deliverable="rank_then_detail")
            bank=language if intent in language.BRANCHES else prior_language
            r["text"]=prefix(r)+opening(r)+bank.render(intent,r["params"],r["language"],rng.randrange(2))
        elif r["object"] in (WIDER,"universe"):
            r["text"]=prefix(r)+live.language.render(r["intent"],r["params"],r["language"],rng.randrange(2),False)
        seen[r["id"]]=r
    return members,list(seen.values())

def validate(rows,old):
    seen={}
    oldids={p["id"] for p in old}
    require([p for p in rows if p["id"] in oldids]==old,"old request drift")
    require(sorted(rows,key=lambda p:(p["at"],p["id"]))==rows,"order")
    for r in rows:
        key=r["intent"]
        chain=key in BRANCHES
        path=BRANCHES[key] if chain else live.PATHS.get(key,[key])
        require(r["steps"]==path and r["id"] not in seen,"path or duplicate")
        require(r["at"].startswith("2025-02-") and r["at"].endswith("Z"),"outside February")
        base=path[:1] if chain else path
        for t in base:
            require(CAT[t]["scope"]==r["scope"] and live.profile(t)==r["mode"],"clock")
            if r["object"] in DAILY_ONLY: require(live.wiki.profile(t)=="daily","unobserved scope")
        require(set(r["params"])==set().union(*(live.params_for(r,t) for t in base)),"extra input")
        if r["parent"]:
            p=seen[r["parent"]]
            require(p["at"]<r["at"] and all(p[k]==r[k] for k in ("tenant","user","scope","object","language","session")),"context")
            if r["action"]=="resend":
                require(all(r[k]==p[k] for k in ("intent","params","text","steps","mode")),"changed resend")
                seen[r["id"]]=r
                continue
            require(r["action"]=="follow_current" and p["steps"][0] in first.FOLLOW and
                    p["params"].items()<=r["params"].items(),"wrong follow")
            require(path[0]==p["steps"][0] if chain else first.FOLLOW[p["steps"][0]]==key,"follow criteria")
        lead=prefix(r)+(opening(r) if chain else "")
        require(r["text"].startswith(lead),"scope")
        bank=language if key in language.BRANCHES else prior_language if chain else live.language
        parsed=bank.parse(r["text"][len(lead):],r["language"])
        require(parsed==(key,r["params"]),"language")
        seen[r["id"]]=r

def objects():
    obj=data(ancestor.OUT/"objects.json")
    spec=data(SOURCE/"universe_manifest.json")
    f=SOURCE/"universe_pages.parquet"
    require(digest(f)==spec["tables"]["pages"]["sha256"],"new member digest")
    with live.wiki.duckdb.connect(":memory:",config={"threads":1}) as db:
        pages=[p for p, in db.execute("SELECT page_id FROM read_parquet(?) ORDER BY page_id",[str(f)]).fetchall()]
    require(len(pages)==len(set(pages))==50000 and not set(pages).intersection(
        obj["wiki"]["all"]+obj["wiki"]["extension"]+obj["wiki"]["universe"]),"scope overlap")
    obj["wiki"][WIDER]=pages
    obj["wiki_rules"][WIDER]=[None,*LABEL]
    return obj

def plan():
    # Entire users for the entire month. Stop using request count alone.
    members,added=[],[]
    n=data(ancestor.OUT/"manifest.json")["count"]
    levels=[dict(wave=0,count=n)]
    while n<SETTINGS["target"]:
        wave=len(members)+1
        group,rows=plan_wave(wave)
        members.append(group)
        added.extend(rows)
        n+=len(rows)
        levels.append(dict(wave=wave,count=n))
    return members,sorted(added,key=lambda r:(r["at"],r["id"])),levels

def build():
    old=ancestor.frozen()
    members,added,levels=plan()
    rows=sorted([*old,*added],key=lambda r:(r["at"],r["id"]))
    require(not {r["user"] for r in old}&{r["user"] for r in added},"user collision")
    validate(rows,old)
    groups=objects()
    require(all(r["object"] in groups[r["scope"]] for r in rows),"unknown group")
    OUT.mkdir(exist_ok=True,parents=True)
    save(OUT/"policy.json",dict(settings=SETTINGS,branches=BRANCHES,glossary=live.RULES,
        origins="Historical observations, constructed questions and arrivals. Same clock and tenants. No result selection."))
    save(OUT/"objects.json",groups)
    save(OUT/"levels.json",levels)
    save(OUT/"users.json",dict(inherited=data(ancestor.OUT/"users.json"),additional=members))
    lines(OUT/"requests.jsonl.gz",[{k:r[k] for k in PUBLIC} for r in rows])
    lines(OUT/"bindings.jsonl.gz",[{k:v for k,v in r.items() if k=="id" or k not in PUBLIC} for r in rows])
    src=[Path(__file__),HERE/"language.py",first.CONF,ancestor.OUT/"manifest.json",ancestor.HERE/"generate.py",
         ancestor.HERE/"language.py",first.HERE/"language.py",live.HERE/"language.py",first.OUT/"calendar.json",
         previous.OUT/"activity.json",SOURCE/"universe_manifest.json",SOURCE/"universe_pages.parquet",
         first.HERE/"generate.py",previous.HERE/"generate.py",live.HERE/"generate.py"]
    meta=dict(count=len(rows),old=len(old),new=len(added),users=len({r["user"] for r in rows}),
              inputs="No rank IDs in requests or private bindings",
              input_sha256={f.relative_to(HISTORY).as_posix():digest(f) for f in src},
              files={f:digest(OUT/f) for f in ("requests.jsonl.gz","bindings.jsonl.gz","policy.json","objects.json","users.json","levels.json")},
              monthly_sha256=sha256(canon(rows).encode()).hexdigest(),intents=Counter(r["intent"] for r in rows),
              scopes=Counter(r["scope"] for r in rows),actions=Counter(r["action"] for r in rows),
              objects=Counter(r["scope"]+"/"+r["object"] for r in rows))
    save(OUT/"manifest.json",meta)
    return meta

def frozen():
    meta=data(OUT/"manifest.json")
    for base,checks in [(HISTORY,meta["input_sha256"]),(OUT,meta["files"])]:
        for k,h in checks.items(): require(digest(base/k)==h,k)
    rows=load_lines(OUT/"requests.jsonl.gz")
    for r,b in zip(rows,load_lines(OUT/"bindings.jsonl.gz"),strict=True):
        require(r["id"]==b["id"] and r.keys()&b.keys()=={"id"},"binding")
        r.update(b)
    require(len(rows)==meta["count"] and sha256(canon(rows).encode()).hexdigest()==meta["monthly_sha256"],"stream")
    validate(rows,ancestor.frozen())
    return rows

if __name__=="__main__": print(build()["scopes"])
