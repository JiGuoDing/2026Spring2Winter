"""Inspect prior business calls against actual input clocks, never select requests."""
from collections import Counter, defaultdict
from datetime import datetime
from bisect import bisect_right
from hashlib import sha256
from pathlib import Path
import json

from expanded.generate import scopes, OUT, HISTORY, CAT, digest, save, canon
from expanded.quality import days
from expanded.replay import audit, require

def changes(rosters):
    points={}
    with scopes.duckdb.connect(":memory:",config={"threads":1}) as db:
        wiki=scopes.checked(scopes.DEFAULT_ROOT,"febversions540/versions.parquet")
        events=db.execute("SELECT page_id,ts FROM read_parquet(?) ORDER BY ts,rev",[wiki]).fetchall()
        require(len(events)==1233,"incorrect event ledger")
        for group,ids in rosters["wiki"].items():
            allowed=set(ids)
            points["wiki",group]=[ts for i,ts in events if i in allowed]
        paths=[str(HISTORY/f"business/filings/portable_staging/{t}.parquet") for t in ("filing","amendment")]
        notices=db.execute("""WITH f AS (SELECT cik,accession,ready FROM read_parquet(?))
                   SELECT cik,ready FROM f UNION ALL
                   SELECT f.cik,a.ready FROM read_parquet(?) a JOIN f ON a.original=f.accession
                   ORDER BY ready""",paths).fetchall()
        counts=days()
        require(len(notices)==sum(counts.values()),"unmatched amendment")
        for group,ids in rosters["filings"].items():
            allowed=set(ids)
            points["filings",group]=[ts for i,ts in notices if i in allowed]
    return points

def compute(rows,trace,points):
    # Compare to the last call with the same *business* request, even when its
    # dates have moved. Separate window movement from updates within a fixed window.
    prev={}
    panels=defaultdict(Counter)
    cases={}
    for r,rec in zip(rows,trace,strict=True):
        require(r["id"]==rec["id"],"unaligned")
        for s in rec["steps"]:
            if not s["sql_calls"]: continue
            name=s["tool"]
            mode=r["mode"]
            at=datetime.fromisoformat(r["at"][:-1])
            obj=r["object"]
            prod=(r["tenant"],name,obj,canon(r["params"]))
            window=tuple(s["bindings"].get(k) for k in ["start","split","stop"])
            if name=="filings/publication_batches":
                window=(r["at"][:10],r["params"]["days"])
            if mode=="daily" and not window[0]:
                raise ValueError("missing daily range")
            member_version=bisect_right(points[r["scope"],obj],at) if mode in ("arrival","filings") else 0
            data=sha256(canon([s["columns"],s["rows"]]).encode()).hexdigest()
            if prod in prev:
                p,old_window,old_version,old_hash=prev[prod]
                require(member_version>=old_version,"clock regressed")
                reason=("moved_window" if window!=old_window else
                        "updated_members" if member_version!=old_version else "unchanged_inputs")
                equal=data==old_hash
                if reason=="unchanged_inputs": require(equal,"unmodeled input change "+r["id"])
                outcome="same" if equal else "different"
                for k in ["total",mode,name]:
                    panels[k][reason+"_"+outcome]+=1
                    if s["rows"] and equal:
                        panels[k][reason+"_nonempty"]+=1
                        if p["action"]==r["action"]=="independent" and p["user"]!=r["user"]:
                            panels[k][reason+"_distinct_independent"]+=1
                if reason=="updated_members" or reason=="moved_window":
                    cases.setdefault(mode+"_"+reason+"_"+outcome,dict(earlier=p["id"],later=r["id"],
                       from_at=p["at"],to_at=r["at"],tool=name,object=obj,window=window,prior_window=old_window,
                       from_version=old_version,to_version=member_version))
            prev[prod]=r,window,member_version,data
    return dict(panels),cases

def run():
    rows,trace,info=audit("dual")
    rosters=json.loads((OUT/"objects.json").read_bytes())
    panels,cases=compute(rows,trace,changes(rosters))
    q=json.loads((OUT/"quality.json").read_bytes())
    for key,label in (("total","all"),("arrival","arrival"),("daily","daily"),("filings","filings"),("opening","opening")):
        expected=q["after"]["counts"][label]
        m=panels[key]
        require(sum(n for k,n in m.items() if k.endswith(("_same","_different")))==expected["demand_again"],"count mismatch")
        require(sum(n for k,n in m.items() if k.endswith("_different"))==expected.get("demand_changed_result",0),"changed")
    report=dict(ordered_result_sha256=info["ordered_result_sha256"],panels=panels,cases=cases,code=digest(Path(__file__)))
    save(OUT/"observations.json",report)
    return report

if __name__=="__main__":
    print(run()["panels"]["total"])
