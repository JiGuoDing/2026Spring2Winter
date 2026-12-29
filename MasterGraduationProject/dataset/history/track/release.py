"""Materialize one chronologically merged version, preserving original line bytes.

Run from dataset/history. python -B -m track.release --publish [--through 11|12]
Without --publish, verify the existing release against the original files.
"""
import argparse,gzip,io,json
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import sha256
from heapq import merge
from pathlib import Path
from time import monotonic
from track import build,policy
from track.build import STAGE,HERE,OUT,RESULTS,HISTORY,FROZEN,PUBLIC
from unified.generate import canon,digest,pin
from unified.replay import require

names=("requests.jsonl.gz","bindings.jsonl.gz","trace.jsonl.gz")
parent_names=("requests.jsonl.gz","bindings.jsonl.gz","dual/trace.jsonl.gz")
def folder(through):
    require(through in (10,11,12),"incomplete wave")
    return OUT if through==10 else RESULTS/("track29_w"+str(through))

def origins():
    with ExitStack() as files:
        streams=[files.enter_context(gzip.open(FROZEN/n)) for n in parent_names]
        for triple in zip(*streams,strict=True):
            a,b,t=map(json.loads,triple)
            require(a["id"]==b["id"]==t["id"] and a["at"]==t["at"],"base row mismatch")
            yield (a["at"],a["id"]),(a|b,t,triple,"inherited")

def newpairs(batch,origin):
    for r,t in batch:
        public={k:r[k] for k in PUBLIC}
        binding={k:v for k,v in r.items() if k=="id" or k not in PUBLIC}
        yield (r["at"],r["id"]),(r,t,tuple(map(build.encode,(public,binding,t))),origin)

def audit_stats():
    return dict(requests=0,sql_calls=0,two_steps=0,actions=Counter(),outcomes=Counter(),first_stage=Counter(),
                by_domain=Counter(),by_tool=Counter(),by_host=Counter(),intents=Counter(),language=Counter())

def count(stats,r,t):
    stats["requests"]+=1
    stats["two_steps"]+=int(len(t["steps"])>1)
    stats["actions"][r['action']]+=1
    stats["language"][r['language']]+=1
    stats["outcomes"][t['status']]+=1
    stats["intents"][r['intent']]+=1
    stats["by_domain"][r['scope']]+=1
    stats["first_stage"][t['steps'][0]['status']]+=1
    for step in t["steps"]:
        require(step["verified"] and step["sql_calls"] in (0,1),"verification")
        if step["sql_calls"]:
            stats['sql_calls']+=1
            stats['by_tool'][step["tool"]]+=1
            stats['by_host'][step["host"]]+=1
    if t["status"]=="denied":require(all(s['sql_calls']==0 and not s['rows'] for s in t['steps']),"denied")

def write(path,blob,publish):
    if publish:pin(path,blob)
    require(path.stat().st_size==len(blob) and digest(path)==sha256(blob).hexdigest(),"release drift "+str(path))

def archive_stream(target,sources,publish):
    seen=set();users=defaultdict(set);stats=defaultdict(audit_stats);outcomes=defaultdict(Counter)
    review_ordered=Counter();by_endpoint=Counter()
    lineage=sha256();business=sha256();old_digests=[sha256() for _ in names];last=None
    handles=[io.BytesIO() for _ in names]
    with ExitStack() as stack:
        streams=[stack.enter_context(gzip.GzipFile(fileobj=h,mode="wb",compresslevel=2,mtime=0)) for h in handles]
        for pos,(r,t,triple,origin) in merge(*sources,key=lambda item:item[0]):
            require((last is None or last<pos) and r["id"] not in seen,"duplicate ID or order")
            require((t["at"],t["id"])==pos and r["at"].startswith("2025-02-"),"response order")
            if r.get("parent"):require(r["parent"] in seen,"orphan request")
            if r.get("case_source"):
                require(r["case_source"] in seen and r["parent"] is None and origin=="tracking","orphan review")
                require(t["derived"]["case_source"]==r["case_source"] and len(t["steps"])==2,"bad linkage")
                outcomes[r["scope"]].update(value[-1] for value in t["steps"][1]["rows"])
                review_ordered[r["at"][:10]]+=1
                by_endpoint[r["scope"]+"/"+r["tenant"]]+=1
            if origin=="inherited":
                for h,b in zip(old_digests,triple,strict=True):h.update(b)
            users[origin].add(r["user"])
            seen.add(r['id']);last=pos
            for k in ("combined",origin):count(stats[k],r,t)
            lineage.update(triple[0]);lineage.update(triple[1])
            semantic=dict(t,steps=[{k:v for k,v in s.items() if k not in ("elapsed_with_reference_ms","sql_ms")} for s in t["steps"]])
            business.update(build.encode(semantic))
            for s,b in zip(streams,triple,strict=True):
                require(b.endswith(b"\n"),"incomplete record")
                s.write(b)
    for h,n in zip(handles,names,strict=True):
        write(target/n,h.getvalue(),publish)
        h.close()
    require(not users["inherited"] & users["new_users"],"user overlap")
    require(users["tracking"]<=users["inherited"]|users["new_users"],"unknown owner")
    require(stats["inherited"]["requests"]==50101 and stats["inherited"]["sql_calls"]==57477,"missing old requests")
    for k,d in stats.items():
        d["users"]=len(users[k]) if k!="combined" else len(users["inherited"]|users["new_users"])
        d["distinct_sql"]=len(d["by_tool"])
    return dict(counts=stats,review_outcomes=outcomes,reviews_by_day=review_ordered,reviews_by_endpoint=by_endpoint,
                lineage_sha256=lineage.hexdigest(),business_sha256=business.hexdigest(),
                old_uncompressed_sha256={k:h.hexdigest() for k,h in zip(names,old_digests,strict=True)})

def load_copies(target):
    """Portable verification without the private executor checkpoints."""
    summary=build.read(target/'summary.json')
    for k,v in summary['files'].items():require(digest(target/k)==v,"file integrity "+k)
    for k,v in summary["code"].items():require(digest(HISTORY/k)==v,"code drift "+k)
    old=iter(origins())
    final=sha256();clock=sha256();last=None;seen=set();counts=audit_stats()
    by_origin=Counter();reviews=[];selected={};logged=[];extra=[]
    with ExitStack() as files:
        streams=[files.enter_context(gzip.open(target/n)) for n in names]
        for raw in zip(*streams,strict=True):
            a,b,t=map(json.loads,raw)
            require(a.keys()==set(PUBLIC) and a.keys() & b.keys()=={'id'} and a["id"]==b["id"]==t["id"],"bad slots")
            r=a|b
            now=(r["at"],r["id"])
            require((last is None or last<now) and r["id"] not in seen and a["at"]==t["at"],"time or ID")
            seen.add(r["id"]);last=now
            count(counts,r,t)
            clock.update(raw[0]);clock.update(raw[1])
            semantic=dict(t,steps=[{k:v for k,v in s.items() if k not in ("elapsed_with_reference_ms","sql_ms")} for s in t["steps"]])
            final.update(build.encode(semantic))
            if r.get("case_source"):
                require(r["case_source"] in selected and r["case_source"] in seen,"no origin")
                require(t==build.checked(r,selected[r["case_source"]],t["steps"]),"review trace")
                reviews.append(r);by_origin["tracking"]+=1
            else:
                if r["steps"][0] in ("growth_top","filings/working_capital"):
                    logged.append((r,t))
                    if r["intent"] in policy.PAGES+policy.COMPANIES:selected[r["id"]]=t["steps"][0]
                if t["steps"][0]["host"]=="local":
                    by_origin["new_users"]+=1;extra.append((r,t))
                else:
                    require(next(old)[1][2]==raw,"inherited observation changed")
                    by_origin["inherited"]+=1
    require(next(old,None) is None and by_origin["inherited"]==50101,"truncated base")
    require(clock.hexdigest()==summary['lineage_sha256'] and final.hexdigest()==summary['business_sha256'],"sequence drift")
    require(all(summary["counts"][origin]["requests"]==n for origin,n in by_origin.items()),"volume drift")
    require(all(value==summary["counts"]["combined"][k] for k,value in counts.items()),"counts drift")
    expected,cases,_=policy.plan(logged,*build.events())
    require(reviews==expected,"not the causal stream")
    with gzip.open(target/'cases.jsonl.gz') as evidence:require(list(map(json.loads,evidence))==cases,"case evidence")
    if extra:
        from track import waves
        from live.replay import scopes
        objects=scopes(FROZEN)
        grouped=build.read(target/'users.json')["additional"]
        expected=[]
        for k,n in enumerate(summary["waves"]):
            members,rows=waves.plan(n)
            require(grouped[k]==members,"unexpected users")
            expected.extend(rows)
        require([r for r,t in extra]==sorted(expected,key=lambda r:(r['at'],r['id'])),"cohort count")
        for r,t in extra:waves.validate(r,t,objects)
    return summary

def release(through,publish):
    inputs=build.validate_sources()
    target=folder(through)
    if not publish:return load_copies(target)
    STAGE.mkdir(exist_ok=True,parents=True)
    if (target/'summary.json').exists():return load_copies(target)
    tracking,cases=build.checkpoint('inherited',build.inherited())
    users=dict(inherited=build.read(FROZEN/'users.json'),additional=[])
    waves_used=list(range(11,through+1))
    wave_proofs=[]
    sources=[origins(),newpairs(tracking,"tracking")]
    if waves_used:
        from track import waves
        for n in waves_used:
            directory=waves.BASE/str(n)
            proof=build.read(directory/'summary.json')
            group=build.read(directory/'group.json')
            require(proof['source']==waves.frozen() and proof['group_sha256']==digest(directory/'group.json'),"wave hash")
            for suffix,field in [('rows','rows_sha256'),('trace','trace_sha256')]:
                require(digest(directory/(suffix+'.jsonl.gz'))==proof[field],"wave files")
            def data(name):
                with gzip.open(directory/(name+'.jsonl.gz')) as f:return list(map(json.loads,f))
            batch=list(zip(data('rows'),data('trace'),strict=True))
            require(len(batch)==proof["count"] and proof["users"]==60,"cut wave")
            users["additional"].append(group);wave_proofs.append(proof)
            reviews,observations=build.checkpoint('wave'+str(n),iter(batch))
            sources.extend((newpairs(batch,'new_users'),newpairs(reviews,'tracking')))
            cases.extend(observations)
    cases.sort(key=lambda r:(r['source_at'],r['source']))
    target.mkdir(exist_ok=True)
    record=archive_stream(target,sources,publish)
    tally=defaultdict(Counter)
    for c in cases:tally[c["scope"]][c["state"]]+=1
    require(record['counts']['tracking']['requests']==sum(v['requested'] for v in tally.values()),'case count')
    paths={'cases.jsonl.gz':gzip.compress(b"".join(map(build.encode,cases)),compresslevel=4,mtime=0),
           'users.json':build.encode(users),'policy.json':build.encode(policy.SETTINGS),'waves.json':build.encode(wave_proofs)}
    for k,v in paths.items():write(target/k,v,publish)
    code=build.code(bool(waves_used))
    code['track/release.py']=digest(HERE/'release.py')
    record.update(inputs=inputs,code=code,files={name:digest(target/name) for name in [*names,*paths]},
                  version=target.name,waves=waves_used,cases=tally,verified_original_lines=True,
                  prior='Original 50,101 requests and frozen two-host receipts copied byte-for-byte per decompressed line.',
                  constructed='User duties and times are constructed, triggered only by delivered ranks and subsequently visible releases.',
                  execution='Added SQL executed locally, every admitted request uncached. Old calls were not re-executed here.',
                  cache_measured=False,sampled=False,model_execution=False)
    write(target/'summary.json',build.encode(record),publish)
    return record

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--through',choices=(10,11,12),type=int,default=10)
    cli.add_argument('--publish',action='store_true')
    args=cli.parse_args()
    output=release(args.through,args.publish)
    print(output['version'],[(k,v['requests'],v['sql_calls']) for k,v in output['counts'].items()],output['cases'],flush=True)
