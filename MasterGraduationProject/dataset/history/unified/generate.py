"""Build one ordered month without reading answers, system performance or cache state."""
from collections import Counter
from datetime import datetime, timedelta
from hashlib import sha256
import gzip
import json
import math
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
HISTORY = HERE.parent
sys.path.append(str(HISTORY.parents[1] / "design/research/public_data_audit_20261224/.deps"))
import duckdb
from unified.language import render, parse, DEFAULTS

RESULTS = HISTORY / "results"
CATALOG = HISTORY / "business/catalog/catalog.json"
CONF = HERE / "config.json"
OUT = RESULTS / "unified_feb_v1"
DAY = timedelta(days=1)
FOLLOW = {"growth_top": "rank_then_check", "filings/working_capital": "filings/ranked_evidence"}
PATHS = {"screen_comparison": ["rank_then_check", "check_then_rank"],
         "filings/asset_brief": ["filings/latest_report", "filings/asset_changes"]}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def canon(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def pin(path, data):
    # No overwrites. Even a same-name development rerun must reproduce exactly.
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("Existing artifact differs: " + str(path))
    else:
        with path.open("xb") as f:
            f.write(data)


def save(path, obj):
    pin(path, (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())


def lines(path, rows):
    raw = "".join(canon(r)+"\n" for r in rows).encode()
    pin(path, gzip.compress(raw, compresslevel=5, mtime=0))


def load_lines(path):
    with gzip.open(path, "rt", encoding="utf8") as f:
        return [json.loads(s) for s in f]


def calendar(c):
    # Only the posting time, never the answer to a task, influences behavior.
    traffic = json.loads((RESULTS/"calendar_days.json").read_bytes())
    manifest = json.loads((RESULTS/"finance_portable_v1.json").read_bytes())
    counts = Counter()
    with duckdb.connect(":memory:", config={"threads":1}) as db:
        for name in ("filing.parquet", "amendment.parquet"):
            p = HISTORY / "business/filings/portable_staging" / name
            if digest(p) != manifest["files"][name]["sha256"]:
                raise ValueError("changed publication ledger")
            for stamp, n in db.execute("select ready,count(*) from read_parquet(?) group by ready", [str(p)]).fetchall():
                counts[stamp] += n
    for i in range(c["days"]):
        day = datetime.fromisoformat(c["start"]) + i*DAY
        last = []
        for k in range(2, 10):
            rec = traffic["days"][(day - k*DAY).strftime("%Y%m%d")]
            if datetime.fromisoformat(rec["ready"].removesuffix("Z")) > day:
                raise ValueError("traffic not released at day start")
            last.append(rec["visits"])
        rise = max(0, last[0]*7/sum(last[1:]) - 1)
        yield dict(day=str(day.date()), latest_stats=str((day-2*DAY).date()), visits=last[0],
                   previous_seven=sum(last[1:]), notices=counts[day],
                   wiki=min(c["max_extra_wiki"], c["visits_response"]*rise),
                   filings=min(c["max_extra_filings"], c["notices_response"]*counts[day]))


def params_for(intent, rng):
    if intent in ("growth_top", "rank_then_check", "check_then_rank", "screen_comparison"):
        p = dict(width_days=rng.choice([3,7]), k=rng.choice([10,20]))
        if intent != "growth_top":
            p["min_edits"] = rng.choice([1,3])
        return p
    if intent == "long_uncited":
        return dict(min_bytes=rng.choice([2048,4096]), k=rng.choice([10,20]))
    if intent == "ref_distribution":
        return dict(threshold=rng.choice([5,10]))
    if intent in ("filings/working_capital", "filings/ranked_evidence"):
        return dict(report_day=rng.choice(["2023-12-31","2024-12-31"]), k=rng.choice([5,10]))
    if intent == "filings/publication_batches":
        return dict(days=rng.choice([1,7]))
    return {}


def poisson(rng, rate):
    n, u = 0, rng.expovariate(1)
    while u < rate:
        n += 1
        u += rng.expovariate(1)
    return n


def generate(c, activity):
    rng = random.Random(c["seed"])
    users, requests = [], []
    for tenant, count in c["tenants"].items():
        for idx in range(count):
            domain = "filings" if tenant == "gamma" or rng.random() >= c["mixed_tenant_wiki_share"] else "wiki"
            topics = c[domain+"_topics"]
            focus = rng.choice(list(topics))
            routine = idx < int(count*c["daily_roster_fraction"])
            intent = rng.choice(topics[focus])
            users.append(dict(user=f"{tenant}-{idx+1:03d}", tenant=tenant, scope=domain, focus=focus,
                              language="en" if rng.random()<c["english_share"] else "zh",
                              calendar=routine, habitual=intent, preferred=params_for(intent,rng)))
    end = datetime.fromisoformat(c["start"])+c["days"]*DAY
    periods = c["shared_hours_utc"]
    for day in activity:
        midnight = datetime.fromisoformat(day["day"])
        for u in users:
            scope = u["scope"]
            topics = c[scope+"_topics"]
            scheduled = int(u["calendar"])
            # A pre-existing subscription may still fire after a grant expires.
            rate = c["baseline_sessions"]*(1+day[scope])-scheduled
            for i in range(scheduled+poisson(rng, rate)):
                routine = i < scheduled
                topic = u["focus"]
                if routine:
                    offset = 8*3600+rng.randrange(3600)
                else:
                    lo, hi, _ = rng.choices(periods, weights=[r[2] for r in periods])[0]
                    offset = rng.randrange(lo*3600, hi*3600)
                    if rng.random() < day[scope]:
                        topic = "audience" if scope=="wiki" else "coverage"
                    elif rng.random() >= c["habit_probability"]:
                        topic = rng.choice(list(topics))
                at = midnight+timedelta(seconds=offset)
                intent = u["habitual"] if routine else rng.choice(topics[topic])
                params = u["preferred"].copy() if routine else params_for(intent,rng)
                session = f"{day['day']}_{u['user']}_{i:02d}"
                base = {k:u[k] for k in ("user","tenant","scope","language")}
                base.update(session=session, topic=topic, source="constructed_from_verified_sql")
                def add(moment, turn, kind, text):
                    if moment >= end:
                        return
                    requests.append(dict(**base, id=session+"-"+str(turn),
                        at=moment.isoformat()+"Z", parent=session+"-0" if turn else None,
                        action=kind, text=text, intent=intent, params=params.copy(),
                        steps=PATHS.get(intent,[intent])))
                text = render(intent,params,u["language"],rng.randrange(2))
                add(at,0,"periodic" if routine else "independent",text)
                if rng.random() < c["resend_probability"]:
                    delay = rng.randint(*c["resend_interval_s"])
                    add(at+timedelta(seconds=delay),1,"resend",text)
                elif intent in FOLLOW and rng.random() < c["follow_probability"]:
                    delay = round(math.exp(rng.uniform(*[math.log(v) for v in c["follow_interval_s"]])))
                    intent = FOLLOW[intent]
                    if intent=="rank_then_check":
                        params["min_edits"] = rng.choice([1,3])
                    add(at+timedelta(seconds=delay),1,"follow_current",
                        render(intent,params,u["language"],rng.randrange(2),follow=True))
    requests.sort(key=lambda r:(r["at"],r["id"]))
    return users,requests


def validate(rows, catalog):
    seen = {}
    for r in rows:
        intent, p = parse(r["text"], r["language"])
        if (intent,p)!=(r["intent"],r["params"]) or r["id"] in seen:
            raise ValueError("intent, language or id mismatch: "+r["id"])
        if r["steps"]!=PATHS.get(intent,[intent]) or any(catalog[t]["scope"]!=r["scope"] for t in r["steps"]):
            raise ValueError("bad plan")
        if (r["parent"] is None) != (r["action"] in ("independent", "periodic")):
            raise ValueError("missing or unexpected parent")
        if r["parent"]:
            par=seen[r["parent"]]
            if par["at"]>=r["at"] or any(par[k]!=r[k] for k in ("user","tenant","session","scope","language")):
                raise ValueError("cross-session or future reference")
            if r["action"]=="resend":
                if r["text"]!=par["text"]:
                    raise ValueError("changed resend")
            elif (r["action"]!="follow_current" or FOLLOW[par["intent"]]!=intent
                  or not par["params"].items()<=p.items()):
                raise ValueError("unbound follow-up")
        seen[r["id"]]=r
    if rows != sorted(rows,key=lambda r:(r["at"],r["id"])):
        raise ValueError("out of order")


def build(out=OUT):
    cfg=json.loads(CONF.read_bytes())
    catalog=json.loads(CATALOG.read_bytes())["entries"]
    activity=list(calendar(cfg))
    users, rows=generate(cfg,activity)
    validate(rows,catalog)
    out.mkdir(exist_ok=True,parents=True)
    save(out/"calendar.json",activity)
    save(out/"users.json",users)
    save(out/"policy.json",dict(configuration=cfg, glossary=DEFAULTS,
         provenance="Constructed questions, tenants and clocks. Historical Wikimedia and SEC data. No observed user traffic.",
         time="UTC. All tasks use the arrival snapshot. Follow-ups request the current ranking.",
         annotation="Rule round-trip only. Human review pending."))
    public_keys=["id","session","parent","tenant","user","at","language","text"]
    lines(out/"requests.jsonl.gz",[{k:x[k] for k in public_keys} for x in rows])
    lines(out/"bindings.jsonl.gz",[{k:v for k,v in x.items() if k not in public_keys or k=="id"} for x in rows])
    end=(datetime.fromisoformat(cfg["start"])+timedelta(hours=cfg["prefix_hours"])).isoformat()+"Z"
    prefix=[r for r in rows if r["at"]<end]
    sources=[CONF,Path(__file__),HERE/"language.py",CATALOG,RESULTS/"calendar_days.json",
             RESULTS/"filing_business_v1.json",RESULTS/"finance_portable_v1.json",RESULTS/"febreplay540.json"]
    files=["requests.jsonl.gz","bindings.jsonl.gz","calendar.json","users.json","policy.json"]
    meta=dict(count=len(rows), prefix_until_exclusive=end, prefix_count=len(prefix),
              input_sha256={p.relative_to(HISTORY).as_posix():digest(p) for p in sources},
              files={k:digest(out/k) for k in files}, prefix_sha256=sha256(canon(prefix).encode()).hexdigest(),
              monthly_sha256=sha256(canon(rows).encode()).hexdigest(), intents=Counter(r["intent"] for r in rows))
    save(out/"manifest.json",meta)
    return meta


def frozen(out=OUT,month=False):
    meta=json.loads((out/"manifest.json").read_bytes())
    for folder, hashes in [(out,meta["files"]),(HISTORY,meta["input_sha256"])]:
        for f,h in hashes.items():
            if digest(folder/f)!=h:
                raise ValueError("changed file: "+f)
    rows=load_lines(out/"requests.jsonl.gz")
    for row,bind in zip(rows,load_lines(out/"bindings.jsonl.gz"),strict=True):
        if row["id"]!=bind["id"] or row.keys()&bind.keys()!={"id"}:
            raise ValueError("unmatched private binding")
        row.update(bind)
    validate(rows,json.loads(CATALOG.read_bytes())["entries"])
    if not month:
        rows=[r for r in rows if r["at"]<meta["prefix_until_exclusive"]]
    key="monthly" if month else "prefix"
    if sha256(canon(rows).encode()).hexdigest()!=meta[key+"_sha256"]:
        raise ValueError("changed ordered sequence")
    return rows


if __name__=="__main__":
    print(json.dumps(build(),indent=2))
