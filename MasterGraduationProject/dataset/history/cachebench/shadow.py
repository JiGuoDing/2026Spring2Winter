"""Recompute decisions on the signed trace. No SQL timings are attributed to these counterfactuals."""
from bisect import bisect_right
from collections import Counter,defaultdict
from datetime import datetime
from hashlib import sha256
from itertools import groupby
from pathlib import Path
from cachebench.core import pack,check,run_day,payload,LIMIT
from cachebench.dispatch import OUT,HERE,SOURCE,HISTORY,plans,data,digest,evidence
from scale.replay import stream
from unified.generate import save
from unified.replay import RULES
from expanded.wiki import DEFAULT_ROOT,CATALOG,duckdb

def version_events():
    path="febversions540/versions.parquet"
    check(digest(DEFAULT_ROOT/path)==CATALOG["source_sha256"][path],"events changed")
    with duckdb.connect(config={"threads":1}) as db:
        return [x for x, in db.execute("select ts from read_parquet(?) order by ts",[str(DEFAULT_ROOT/path)]).fetchall()]

def truth():
    m=data(SOURCE/"dual/summary.json")
    check(digest(SOURCE/"dual/trace.jsonl.gz")==m["trace_sha256"],"unsigned trace")
    return stream(SOURCE/"dual/trace.jsonl.gz")

def expected(t):
    steps=[] if t["status"]=="denied" else t["steps"]
    return sha256(pack(payload(t["status"],t["derived"],steps))).hexdigest()

def by_day():
    jobs=plans()
    for day,items in groupby(truth(),key=lambda t:t["at"][:10]):
        ref={t["id"]:t for t in items}
        for host in ("gpu04","gpu05"):
            rs=jobs.pop((host,day))
            group={r["id"]:ref.pop(r["id"]) for r in rs}
            yield host,day,rs,group
        check(not ref,"unused reference")
    check(not jobs,"missing day")

class Recorded:
    def __init__(self,ref,events):
        self.ref=ref
        self.events=events

    def state(self,r):
        now=datetime.fromisoformat(r["at"][:-1])
        ok=any(t==r["tenant"] and s==r["scope"] and datetime.fromisoformat(a)<=now<datetime.fromisoformat(b)
               for t,s,a,b in RULES)
        day=r["at"][:10]
        return ok, (day,bisect_right(self.events,now)) if r["mode"]=="arrival" else day

    def call(self,r,i,args,steps):
        return self.ref[r["id"]]["steps"][i]

def decisions(block):
    return sha256(pack([[e["id"],e["final"],e["tools"],e["sha"]] for e in block["events"]])).hexdigest()

def simulate():
    counters=defaultdict(Counter)
    events=version_events()
    checks={}
    for host,day,rs,group in by_day():
        oracle={k:expected(t) for k,t in group.items()}
        backend=Recorded(group,events)
        for size in [64,256,1024,4096]:
            for arm in (["final","joint","separate"] if size==1024 else ["final","joint"]):
                block=run_day(rs,backend,arm,size*1024)
                c=counters[str(size)+"_"+arm]
                check(len(rs)==len(block["events"]),"length")
                for e in block["events"]:
                    check(e["sha"]==oracle[e["id"]],"unequal "+e["id"])
                    c["requests"]+=1
                    c["final_hits"]+=int(bool(e["final"]))
                    c["tool_hits"]+=sum(v is not None for v in e["tools"])
                    c["sql"]+=e["tools"].count(None)
                for p in block["pools"]:
                    for key in ("evicted","oversize","written_bytes","expired"): c[key]+=p.get(key,0)
                    check(p["peak"]<=size*1024,"over budget")
                if size*1024==LIMIT and arm!="separate":
                    checks[host+"_"+day+"_"+arm]=dict(decisions=decisions(block),pools=block["pools"])
        if host=="gpu05": print(day,flush=True)
    check(len(checks)==112,"segments")
    result=dict(kind="offline replay of signed results only",settings="KiB per domain; separate doubles total capacity",
                code=digest(Path(__file__)),build=evidence(),checks=checks,totals=dict(counters))
    save(OUT/"shadow.json",result)
    return result

if __name__=="__main__": print(simulate()["totals"])
