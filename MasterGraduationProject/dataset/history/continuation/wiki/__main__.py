"""Re-evaluate every consecutive growth subscription pair. No generation or change to the source."""
from collections import Counter
from contextlib import closing
from datetime import date
from hashlib import sha256
import gzip
import json
from statistics import median

from continuation.wiki import Backend, TOOL, PARENT, PATH, COLUMNS, TYPES, SQL_HASHES, DAY, text
from revisit.observations import ROOT, MANIFEST, TRACE, provenance, require, returns

OUTPUT = ROOT/"results/continuation_wiki"


def encode(obj):
    return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n").encode()


def pairs():
    recent = {}
    for n,(r,t) in enumerate(returns(),1):
        if r["action"]!="periodic" or r["steps"][0]!=PARENT:
            continue
        parent = t["steps"][0]
        require(parent["tool"]==PARENT and parent["host"]=="gpu04" and r["parent"] is None
                and r["intent"]==PARENT and r["scope"]=="wiki" and r["mode"]=="daily"
                and r["object_reason"]=="subscription" and parent["verified"],"periodic input")
        user = r["user"]
        if user in recent:
            j,old,rank = recent[user]
            require(all(r[k]==old[k] for k in ("object","params","tenant")) and old["session"]!=r["session"] and
                    date.fromisoformat(old["at"][:10])+DAY==date.fromisoformat(r["at"][:10]),"subscription changed")
            yield j,old,rank,n,r,parent
        else:
            require(r["at"][:10]=="2025-02-01","unexpected first day")
        recent[user] = n,r,parent
    require(n==50101 and len(recent)==11 and all(r["at"][:10]=="2025-02-28" for _,r,_ in recent.values()),
            "coverage drift")


def audit(engine):
    pins = provenance()["inputs_sha256"]
    fields = ("status","tool","columns","rows","scope","scope_sha256","scope_size","origin_tenant",
              "sql_sha256","reference_sha256","as_of","snapshot","bindings")
    records,elapsed,states,outcomes = [],[],Counter(),Counter()
    users,scopes,days,tenants,distinct = set(),set(),set(),set(),set()
    changed,positive,up,missing,short = 0,0,0,0,0
    for j,old,saved,n,r,current in pairs():
        scope,p,at,tenant = r["object"],r["params"],r["at"],r["tenant"]
        first,second = engine.follow(scope,p,at,tenant)
        require(first["verified"] and second["verified"] and first["status"]=="ok" and
                all(first[k]==saved[k] for k in fields),"previous board does not match")
        require(current["status"]=="ok" and current["as_of"]==second["as_of"] and
                current["snapshot"]==second["snapshot"] and current["scope_sha256"]==second["scope_sha256"] and
                second["source_rows_sha256"]==saved["reference_sha256"],"source binding")
        lookup = {row[0]:(i,row[3]) for i,row in enumerate(current["rows"],1)}
        require(len(lookup)==len(current["rows"]),"duplicate rank")
        for i,row in enumerate(second["rows"],1):
            index,page,old_value,dropped,crossed,added,delta,new_value,pos,count,cut,gain,result = row
            require(i==index and [page,old_value]==[saved["rows"][i-1][k] for k in (0,3)],"rank ordering")
            require((page in lookup)==(result=="retained") and (page not in lookup or
                    lookup[page]==(pos,new_value)),"current membership")
            require((cut,gain)==(next(((k,v[1]) for k,v in lookup.items() if v[0]==p["k"]), (None,None)))
                    and len(lookup)==min(p["k"],count),"current cutoff")
            if result=="missing_new_day":
                require(added is None and delta is None and new_value is None and pos is None,"fabricated visits")
            else:
                require(delta==new_value-old_value==dropped-2*crossed+added,"gain identity")
            outcomes[result]+=1
            if result=="below_cut":
                positive += new_value>0
                up += delta>0
        rows=second["rows"]
        short += rows[0][10] is None
        changed += any(x[-1]!="retained" for x in rows)
        missing += any(x[-1]=="missing_new_day" for x in rows)
        users.add(r["user"]);scopes.add(scope);days.add(at[:10]);tenants.add(tenant)
        states[first["status"]]+=1
        elapsed.append(second["sql_ms"])
        distinct.add(second["reference_sha256"])
        records.append(dict(v5_row=n,previous_row=j,id=r["id"],previous_id=old["id"],scope=scope,tenant=tenant,
                            previous_at=old["at"],at=at,params=p,source_snapshot=first["snapshot"],
                            snapshot=second["snapshot"],parent_rows_sha256=first["reference_sha256"],
                            current_rows_sha256=current["reference_sha256"],source_bounds=first["bindings"],
                            bindings=second["bindings"],rows=rows,reference_sha256=second["reference_sha256"]))
    require(len(records)==297 and len(days)==27,"not all adjacent pairs")
    blob=gzip.compress(b"".join(map(encode,records)),mtime=0)
    sample=records[0]
    report=dict(tool=TOOL,parent=PARENT,source_requests=50101,candidate_parents=len(records)+len(users),
                users=len(users),first_days=len(users),covered=len(records),parent_status=dict(states),
                verified_continuations=len(elapsed),returned_rows=sum(outcomes.values()),outcomes=dict(outcomes),
                lists_missing_a_prior_member=changed,lists_missing_a_measurement=missing,lists_without_kth=short,
                below_cut_with_positive_gain=positive,below_cut_with_improved_gain=up,
                distinct_nonempty_results=len(distinct),scopes=sorted(scopes),tenants=sorted(tenants),days=sorted(days),
                columns=COLUMNS[TOOL],types=TYPES[TOOL],sql_sha256=SQL_HASHES[TOOL],
                source_manifest_sha256=MANIFEST,trace_sha256=pins["results/scale_feb_v5/"+TRACE],
                source_pins=pins,input_hashes=engine.source_hashes,files={"checks.jsonl.gz":sha256(blob).hexdigest()},
                output_sha256=sha256(b"".join(map(encode,records))).hexdigest(),
                code={p.name:sha256(p.read_bytes()).hexdigest() for p in (PATH,PATH.with_name("__init__.py"),
                      PATH.with_name("__main__.py"))},
                example=dict(v5_row=sample["v5_row"],**text(TOOL,sample["scope"],sample["params"],sample["at"])),
                note="All adjacent daily growth subscriptions. The previous board is reconstructed at the prior "
                     "UTC midnight. Separate current receipts are used only to validate the returned rows. "
                     "No request insertion, observed user follow-up, caching or sample eligibility implied.")
    return report,blob,elapsed


def main():
    with closing(Backend()) as backend:
        require(backend.db.execute("SELECT current_setting('threads')").fetchone()==(1,), "one thread")
        report,blob,elapsed=audit(backend)
    OUTPUT.mkdir(exist_ok=True)
    for name,raw in (("checks.jsonl.gz",blob),("summary.json",encode(report))):
        path=OUTPUT/name
        if path.exists():
            require(path.read_bytes()==raw,"stored result changed "+name)
        else:
            with path.open("xb") as f:
                f.write(raw)
        require(path.read_bytes()==raw,"readback failure")
    print({k:v for k,v in report.items() if k not in ("days","code","input_hashes","source_pins","example","types","columns")})
    print("Follow-up SQL+fetch median ms",median(elapsed))


if __name__=="__main__":
    main()
