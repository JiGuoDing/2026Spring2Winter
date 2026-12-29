"""Check cross-user first-step recurrence in a signed February release. Standard library only.

Usage in dataset/history: python -B -S stability29.py track29_w12 [--save]
or python -B -S stability29.py grow29 [--save]. Existing reports are compared bytewise.
The original request stream, its ordering, authorization and signed receipts remain unchanged.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from contextlib import ExitStack
from datetime import datetime, timedelta
from hashlib import file_digest,sha256
from pathlib import Path
from typing import NamedTuple
import argparse
import gzip
import json

from track.overlap import Compressed

D = Path(__file__).resolve().parent
R = D / "results"
BASE = "track29_w12"
MARKERS = {BASE:D/"private/track29/track29_w12_verified.json",
           "grow29":D/"private/grow29/verified.json"}
PINS = {
    "track/overlap.py":"ed6ed68e0ba8b4861b5871b398b91f4a9334a421caeaf0327111183ba4270cb7",
    "expanded/wiki.py":"d776d10b2c1342df6c7cf6469ff8a79f53e3e78e7e2e0674749072fa0bb8eea0",
    "expanded/sec.py":"d81492711207769f09836be56cace0541c33ac1ac7b42c28b122cd7a92418127",
    "business/growth_top.sql":"129ed7723756dcdacf4c5e82858be37dc3c2c145b65c5f15eab04bd6eebe1653",
    "results/filing_business_v1.json":"eb655c1c9934c17f076b960885fbe0b5e4cc04190bb86449b63627a39bfc1f89",
    "results/track29_overlap.json":"7710e5cc48ea591c012f43bc537567a2218fedfe9b18743cfb3140229e6d7af7",
    "private/track29/track29_w12_verified.json":"be1a576234911f7c40c23d25ad6e50892224d8ac27d7fb5131c1a5a2ef69bd43",
}
STANDARD, STRICT, STATE = "tool_snapshot", "literal", "same_snapshot"
MODES = (STANDARD,STRICT,STATE)
DOMAINS = ("filings","wiki")
REVIEW = "scheduled_review"
MEASURES = ("requests","denied","empty","ok","ok_two_step","any_prior","cross_user","cross_intent",
            "cross_intent_new","cross_intent_new_two_step","independent_both_cross_user",
            "independent_both_cross_intent","independent_both_cross_intent_new_two_step",
            "other_intent_than_origin","input_output_conflict")
DIST_INDICATORS = ("cross_user","cross_intent","cross_intent_new_two_step")
DAY = timedelta(days=1)


def need(test, why):
    if not test:
        raise ValueError(why)


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()


def fp(data):
    return sha256(json.dumps(data, separators=(',',':'), sort_keys=True, allow_nan=False).encode()).digest()


def cohorts(users, waves):
    need(waves==list(range(11,waves[-1]+1)), "incomplete addition order")
    members={}
    for i,group in zip(waves,users["additional"],strict=True):
        batch={u["user"]:u["tenant"] for u in group["users"]}
        need(len(group["users"])==len(batch)==60 and
             Counter(batch.values())==dict(alpha=30,beta=20,gamma=10),"incomplete user batch")
        for u,t in batch.items():
            need(u not in members and u.startswith(t+"-"),"duplicate user")
            members[u]=max(12,i)
    def base_users(node):
        if "inherited" not in node:
            return list(node)
        blocks=node["additional"]
        if isinstance(blocks,dict):
            blocks=[blocks]
        return base_users(node["inherited"])+[r["user"] for w in blocks for r in w["users"]]
    for u in base_users(users["inherited"]):
        need(u not in members,"duplicate original user")
        members[u]=12
    need(len(members)==900+60*(waves[-1]-12),"user count")
    return members


def stream(directory, summary, members):
    """Read each compressed file once. Also verify the protected 58,630 rows in extended versions."""
    names=["requests.jsonl.gz","bindings.jsonl.gz","trace.jsonl.gz"]
    baseline=R/BASE
    with ExitStack() as stack:
        archived=[Compressed(stack.enter_context((directory/name).open("rb"))) for name in names]
        active=[stack.enter_context(gzip.GzipFile(fileobj=f)) for f in archived]
        prev=("", "")
        seen=set()
        seen_users=set()
        outcome=Counter()
        old=[sha256() for _ in names]
        if directory!=baseline:
            original=[stack.enter_context(gzip.open(baseline/name,"rb")) for name in names]
        else:
            original=None
        for raw in zip(*active,strict=True):
            r,b,t=map(json.loads,raw)
            pos=(r["at"],r["id"])
            need(r["id"]==b["id"]==t["id"] and r["at"]==t["at"] and r.keys()&b.keys()=={"id"}
                 and pos>prev and r["id"] not in seen,"order or alignment")
            prev=pos
            seen.add(r["id"])
            need(r["user"].startswith(r["tenant"]+"-") and r["user"] in members,"user/tenant mismatch")
            seen_users.add(r["user"])
            outcome[t["status"]]+=1
            if members[r["user"]]==12:
                if original:
                    need(tuple(f.readline() for f in original)==raw,"drift in earlier release")
                for h,s in zip(old,raw):
                    h.update(s)
            yield r|b,t
        if original:
            need(all(f.readline()==b"" for f in original),"omitted inherited rows")
        for n,f in zip(names,archived):
            need(f.digest.hexdigest()==summary["files"][n],"changed "+n)
        totals=summary["counts"]["combined"]
        need(len(seen)==totals["requests"] and outcome==totals["outcomes"] and
             seen_users==members.keys() and len(seen_users)==totals["users"],"incomplete requests")
        if directory!=baseline:
            proof=read(R/("stability29_"+BASE+".json"))
            need([d.hexdigest() for d in old]==proof["inherited_uncompressed_sha256"],"base digest mismatch")
        return [d.hexdigest() for d in old]


class Row(NamedTuple):
    at:str
    user:str
    tenant:str
    intent:str
    first:str
    domain:str
    action:str
    wave:int
    status:str
    multi:bool
    key:bytes
    output:bytes
    strict:bytes
    clock:str
    origin_intent:str


def item(r,t,wave,rules,origins):
    at=r["at"]
    when=datetime.fromisoformat(at[:-1])
    need(at==when.isoformat(timespec="seconds")+"Z" and at.startswith("2025-02-"),"month/time")
    dom=r["scope"];obj=r["object"];tenant=r["tenant"]
    steps=t["steps"];s=steps[0];tool=s["tool"];review=r["action"]==REVIEW
    need(dom in DOMAINS and t["status"] in ("denied","ok","empty") and
         [v["tool"] for v in steps]==r["steps"][:len(steps)] and
         all(v["verified"] and "error" not in v for v in steps) and
         review==("case_source" in r),"unverified task")
    active=tuple((lo,hi) for name,scope,lo,hi in rules if (tenant,dom)==(name,scope)
                 and lo<=when<hi)
    status=s["status"]
    need(status==t["status"] and bool(active)==(status!="denied"),"authorization or first-step status")
    common=(at,r["user"],tenant,r["intent"],tool,dom,r["action"],wave,status,len(steps)>1)
    if status=="denied":
        need(not review and not s["rows"] and s["sql_calls"]==0,"denied row")
        return Row(*common,b"",b"",b"","","")
    need(s["sql_calls"]==1 and bool(s["rows"])==(status=="ok") and s["snapshot"] and
         len(s["sql_sha256"])==len(s["reference_sha256"])==64,"missing SQL evidence")
    origin=""
    if review:
        prior=origins[r["case_source"]]
        need(prior[0]<at and prior[1]==r["user"] and prior[2]==tool and
             t["derived"]["case_source"]==r["case_source"],"bad review origin")
        origin=prior[3]
    elif tool in ("growth_top","filings/working_capital") and status=="ok":
        origins[r["id"]]=(at,r["user"],tool,r["intent"])
    if status=="empty":
        need(not review,"empty review")
        return Row(*common,b"",b"",b"","","")
    bindings=s["bindings"].copy()
    clock="";extra=b""
    if dom=="wiki":
        need(s["scope"]==obj and s.get("origin_tenant",tenant)==tenant and
             r["mode"] in ("arrival","daily"),"page scope")
        day=when.date()-(DAY if review else timedelta(0))
        expected=at if r["mode"]=="arrival" else day.isoformat()+"T00:00:00Z"
        tag=f'{r["mode"]}/{obj}/{day}'
        need(s["as_of"]==expected and (s["snapshot"]==tag if r["mode"]=="daily" else
             s["snapshot"].startswith(tag+"/")),"wiki snapshot")
        underlying=s["input_snapshot"]
        if tool=="growth_top":
            need(s["sql_sha256"]==PINS["business/growth_top.sql"] and r["mode"]=="daily" and
                 any(lo<=datetime.fromisoformat(expected[:-1])<hi for lo,hi in active),"growth dependency")
            extra=fp(underlying)
            underlying=None
        detail=[s["scope_sha256"],s["scope_size"],s["as_of"],underlying,
                s.get("executed_sql_sha256"),s.get("sql_variant")]
    else:
        clock=bindings.pop("clock")
        need(bindings["tenant"]==tenant and clock==at and s["portfolio"]==obj and
             s["snapshot"].startswith("filings-v2/"+at[:10]+"/"),"filing scope")
        detail=[s["portfolio_sha256"],s["portfolio_size"],s["scoped_sql_sha256"],s["scope_bindings"],
                s["visible_reports"],s["pending_corrections"]]
    key=fp([dom,tenant,[(a.isoformat(),b.isoformat()) for a,b in active],obj,tool,s["sql_sha256"],
            bindings,r["mode"],s["snapshot"],detail])
    output=fp([s["columns"],s["rows"]])
    return Row(*common,key,output,extra,clock,origin)


def row_flags(x,history,mode):
    """For each condition, first cohort size with a matching source; no pair weighting."""
    first={}
    within=set()
    source_users=set()
    def add(key):
        if key not in first or y.wave<first[key]:
            first[key]=y.wave
        if x.wave==y.wave:
            within.add(key)
    for y in history:
        if y.at>=x.at or y.action==REVIEW or y.status!="ok":
            continue
        if mode!=STATE and x.clock!=y.clock:
            continue
        if mode==STRICT and x.strict!=y.strict:
            continue
        if x.output!=y.output:
            add("input_output_conflict")
            continue
        add("any_prior")
        if x.intent==y.intent:
            add("same_intent")
        if x.user==y.user:
            continue
        add("cross_user")
        source_users.add(y.user)
        if x.origin_intent and x.origin_intent!=y.intent:
            add("other_intent_than_origin")
        both=x.action==y.action=="independent"
        if both:
            add("independent_both_cross_user")
        if x.intent!=y.intent:
            add("cross_intent")
            if both:
                add("independent_both_cross_intent")
    return first,within,source_users


def flags(x,first,within,level):
    raw=set(within) if level is None else {k for k,v in first.items() if v<=level}
    if "cross_intent" in raw and "same_intent" not in raw:
        raw.add("cross_intent_new")
        if x.multi:
            raw.add("cross_intent_new_two_step")
            if "independent_both_cross_intent" in raw:
                raw.add("independent_both_cross_intent_new_two_step")
    raw.discard("same_intent")
    raw.update(["requests",x.status])
    if x.status=="ok" and x.multi:
        raw.add("ok_two_step")
    return raw


def expand(c):
    return {k:c[k] for k in MEASURES}


def group(table, name, x, keys):
    for suffix in ("all",x.domain):
        table[name+"/"+suffix].update(keys)


def concentration(c):
    ordered=sorted(c.values(),reverse=True)
    n=sum(ordered)
    return dict(total=n,distinct=len(c),largest=max(ordered,default=0),top_ten=sum(ordered[:10]),
                effective_count=round(n*n/sum(k*k for k in ordered),3) if n else None)


class Audit:
    def __init__(self,last):
        self.last=last
        self.hist=defaultdict(list)
        self.day=0
        self.outputs={mode:defaultdict(Counter) for mode in MODES}
        self.concentrations=defaultdict(Counter)
        self.earlier_users=defaultdict(set)
        self.users=defaultdict(set)
        for table in self.outputs.values():
            for dimension,labels in [
                ("week",range(1,5)),("tenant",["alpha","beta","gamma"]),
                ("action",["scheduled_review","independent","periodic","resend","follow_current"]),
                ("target",["regular","review"]),("cohort",range(13,last+1)),("within",range(13,last+1)),
                ("base_sources",range(13,last+1)),("cumulative",range(12,last+1)),
                ("all_sources",range(13,last+1))]:
                for label in labels:
                    for domain in ("all",*DOMAINS):
                        table[f"{dimension}/{label}/{domain}"]
            if table is self.outputs[STANDARD]:
                for name,labels in (("cohort_regular",range(13,last+1)),("cohort_review",range(13,last+1)),
                                    ("cohort_without_growth",range(13,last+1)),("week_review",range(1,5)),
                                    ("week_regular",range(1,5)),("tenant_regular",["alpha","beta","gamma"]),
                                    ("tenant_review",["alpha","beta","gamma"])):
                    for label in labels:
                        for domain in ("all",*DOMAINS):
                            table[f"{name}/{label}/{domain}"]
            for name in ("added","all","added_regular","regular_without_growth",
                         "regular_without_ranks","added_without_growth"):
                for domain in ("all",*DOMAINS):
                    table[f"{name}/{domain}"]

    def add(self,x):
        day=int(x.at[8:10])
        if self.day!=day:
            # All first-step signatures contain a dated snapshot. A following-day
            # growth review alone may use yesterday's UTC snapshot.
            self.hist=defaultdict(list,{k:v for k,v in self.hist.items()
                if v[-1].at[:10]==f"2025-02-{day-1:02d}" and v[-1].first=="growth_top"})
            self.day=day
        source=self.hist.get(x.key,[]) if x.status=="ok" else []
        label="review" if x.action==REVIEW else "regular"
        for mode,table in self.outputs.items():
            first,within,sources=row_flags(x,source,mode)
            full=flags(x,first,within,self.last)
            group(table,"all",x,full)
            group(table,"week/"+str((day-1)//7+1),x,full)
            group(table,"tenant/"+x.tenant,x,full)
            group(table,"action/"+x.action,x,full)
            group(table,"target/"+label,x,full)
            if label=="regular":
                if x.first!="growth_top":
                    group(table,"regular_without_growth",x,full)
                    if x.first!="filings/working_capital":
                        group(table,"regular_without_ranks",x,full)
                if x.wave>12:
                    group(table,"added_regular",x,full)
                    if x.first!="growth_top":
                        group(table,"added_without_growth",x,full)
            for w in range(x.wave,self.last+1):
                group(table,"cumulative/"+str(w),x,flags(x,first,within,w))
            if x.wave>12:
                group(table,"added",x,full)
                group(table,"cohort/"+str(x.wave),x,flags(x,first,within,x.wave))
                group(table,"within/"+str(x.wave),x,flags(x,first,within,None))
                group(table,"base_sources/"+str(x.wave),x,flags(x,first,within,12))
                group(table,"all_sources/"+str(x.wave),x,full)
            if mode==STANDARD:
                group(table,"tool/"+x.first,x,full)
                group(table,"intent/"+x.intent,x,full)
                group(table,"week_"+label+"/"+str((day-1)//7+1),x,full)
                group(table,"tenant_"+label+"/"+x.tenant,x,full)
                if x.wave>12:
                    group(table,"cohort_"+label+"/"+str(x.wave),x,flags(x,first,within,x.wave))
                    if x.first!="growth_top" and label=="regular":
                        group(table,"cohort_without_growth/"+str(x.wave),x,flags(x,first,within,x.wave))
                if x.status=="ok":
                    for token in ("all",x.domain):
                        self.users[token].add(x.user)
                        self.earlier_users[token].update(sources)
                        for metric in DIST_INDICATORS:
                            if metric in full:
                                self.concentrations[(metric,token,"user")][x.user]+=1
                                self.concentrations[(metric,token,"sql")][x.first]+=1
                                self.concentrations[(metric,token,"intent")][x.intent]+=1
                                self.concentrations[(metric,token,"object_key")][x.key]+=1
        if x.status=="ok" and x.action!=REVIEW:
            self.hist[x.key].append(x)

    def result(self):
        result={}
        for mode,table in self.outputs.items():
            for domain in ("all",*DOMAINS):
                total=table["all/"+domain]
                need(total==table[f"cumulative/{self.last}/{domain}"],"last wave")
                for dim in ("week","tenant","action","target"):
                    parts=[v for k,v in table.items() if k.startswith(dim+"/") and k.endswith("/"+domain)]
                    need(sum(parts,Counter())==total,"breakdown "+dim)
                need(total['requests']==sum(total[k] for k in ('ok','denied','empty')),"count")
            result[mode]={k:expand(c) for k,c in sorted(table.items())}
        for domain in ("all",*DOMAINS):
            for metric in ("any_prior","cross_user","cross_intent"):
                a,b,c=[result[k]["all/"+domain][metric] for k in (STRICT,STANDARD,STATE)]
                need(a<=b<=c,"non-monotone "+metric)
        dist={k:dict(eligible_users=len(self.users[k]),earlier_cross_users=len(self.earlier_users[k]),
               groups={m:{field:concentration(self.concentrations[(m,k,field)]) for field in
                            ("user","intent","sql","object_key")} for m in DIST_INDICATORS})
              for k in ("all",*DOMAINS)}
        return result,dist


def analyze(version):
    for name,h in PINS.items():
        need(digest(D/name)==h,"frozen input changed "+name)
    directory=R/version
    marker=MARKERS[version]
    proof=read(marker)
    summary=read(directory/"summary.json")
    need(proof["summary_sha256"]==digest(directory/"summary.json"),"unverified release")
    if version==BASE:
        need(proof["checked"] and proof["files"]==summary["files"],"base files changed")
    else:
        need(proof["ordered_prior_bytes"] and proof["full_trigger_replay"] and
             proof["requests"]==summary["counts"]["combined"]["requests"] and
             proof["users"]==summary["counts"]["combined"]["users"] and
             proof["parent_sha256"]==read(MARKERS[BASE])["summary_sha256"] and
             digest(directory/"levels.json")==summary["files"]["levels.json"],"unverified growth")
    for name in ("users.json","policy.json"):
        need(digest(directory/name)==summary["files"][name],"roster/policy changed")
    members=cohorts(read(directory/"users.json"),summary["waves"])
    rules=[(a,b,datetime.fromisoformat(lo),datetime.fromisoformat(hi))
           for a,b,lo,hi in read(R/"filing_business_v1.json")["report"]["rules"]]
    last=max(members.values())
    result=Audit(last)
    origins={}
    it=stream(directory,summary,members)
    while True:
        try:
            r,t=next(it)
        except StopIteration as e:
            old=e.value
            break
        result.add(item(r,t,members[r["user"]],rules,origins))
    groups,dist=result.result()
    if version==BASE:
        prev=read(R/"track29_overlap.json")["counts"]
        for m in MODES:
            for dom in DOMAINS:
                review=groups[m]["target/review/"+dom]
                need(review["requests"]==prev[dom]["reviews"] and
                     review["cross_user"]==prev[dom][m]["other_user_nonreview"],"frozen reviews "+m+dom)
    else:
        base=read(R/("stability29_"+BASE+".json"))
        need(base["script"]==digest(Path(__file__)),"base analysis script")
        for m in MODES:
            for dom in (*DOMAINS,"all"):
                need(base["groups"][m]["all/"+dom]==groups[m]["cumulative/12/"+dom],"inherited metrics")
        for row in read(directory/"levels.json"):
            need(groups[STANDARD][f'cumulative/{row["wave"]}/all']["requests"]==row["requests"],"level mismatch")
    return dict(release=version,script=digest(Path(__file__)),inputs=PINS,release_summary=proof["summary_sha256"],
                receipt=digest(marker),inherited_uncompressed_sha256=old,users=len(members),last_wave=last,
                groups=groups,concentration=dist,cache_measured=False,
                definitions={
                    "unit":"Count later requests, never pairs. All first-step observations are evaluated. Empty results and denied requests remain in totals, never used as sources or matches.",
                    "source":"Strictly earlier, nonempty, verified first steps of non-review requests, including routine resends. Time is arrival, not completion. Same tenant, active grant period, object roster and SQL including variants, first-step bindings, ordered columns and rows. Request-level parameters outside the first calculation do not enter its key.",
                    "literal":"Identical receipt snapshot tags and exact execution times where bound. Host, elapsed time and request arrival apart from actual input clocks are ignored.",
                    "tool_snapshot":"As literal except that growth_top depends on its fixed daily traffic snapshot, not the page-revision input_snapshot. Other SQL keep all version tags and time bindings, including arrival-mode Wiki and filings.",
                    "same_snapshot":"As tool_snapshot, additionally allowing filings clock to vary within one identical dated visibility snapshot and grant. Sensitivity only. Wiki arrival time remains bound.",
                    "cross_user":"There exists a different user as source. Independent_both restricts both endpoints to independent questions.",
                    "cross_intent":"The same source differs in user AND business intent. For scheduled reviews the target intent is the review. Other_intent_than_origin additionally compares the source intent with the prior original intent.",
                    "cross_intent_new":"Cross_intent with no earlier eligible regular source (any user) having that same target intent and matching first step. Conservative proxy only, not a whole-answer match test. Two_step requires two executed target steps.",
                    "cumulative":"Complete month with original 900 users through wave 12 and all waves up to label N. Sorted by (arrival,id), excluding same-time observations.",
                    "cohort":"Targets restricted to new members in N. Sources restricted to users through N. No target user overlaps another cohort. Same underlying month and objects, not independent trials.",
                    "within":"Sources and targets both restricted to cohort N. Equal-sized disjoint users. All_sources instead has targets N with all release users as sources.",
                    "regular_without_growth":"No scheduled reviews, targets with first step other than growth_top. Without_ranks also excludes filings/working_capital. Other first-step tools can still provide rankings. Indicators overlap; do not add them.",
                    "base_sources":"Targets in cohort N, sources only among original 900 users. Added means all post-12 targets against all release users. Week starts on Feb 1 and groups seven UTC days. Older arrivals remain eligible across weeks.",
                    "concentration":"Tool_snapshot only. Unique target users and keys with each indicator. Top ten counts, not percentages. Effective count is inverse HHI. Object_key means input calculation key, not individual page. Earlier_cross_users is a union of all eligible matching source users.",
                    "limits":"Constructed February workload. No prediction of production repetition, execution overlap, cache hits or time saved. A strict arrival timestamp makes literal cross-arrival matches impossible for those first steps.",
                })


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version",choices=MARKERS)
    parser.add_argument("--save",action="store_true")
    args=parser.parse_args()
    report=analyze(args.version)
    payload=(json.dumps(report,sort_keys=True,separators=(",",":"))+"\n").encode()
    path=R/("stability29_"+args.version+".json")
    if args.save and not path.exists():
        with path.open("xb") as out:
            out.write(payload)
    if path.exists():
        need(path.read_bytes()==payload,"report drift")
    print(report["groups"][STANDARD]["all/all"],sha256(payload).hexdigest(),flush=True)


if __name__=="__main__":
    main()
