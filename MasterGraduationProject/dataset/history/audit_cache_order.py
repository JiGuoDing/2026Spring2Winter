"""Paired order audit. Restore per-domain day totals before comparing strategies."""
from collections import defaultdict,Counter
from pathlib import Path
import json
import sys
from cachebench.core import check
from cachebench.dispatch import data,digest,HISTORY,OUT,name,folder,read
from cachebench.shadow import decisions
from repeat_cache_order import DIRECTORY,signature
from unified.generate import save,canon
from unified.distribute import send,HOSTS
from chain.distribute import _check_receipts

ROOT=Path(__file__).resolve().parent
UPSTREAM=HISTORY/"results/continuity_distribution.json"
SUMMARY=DIRECTORY/"summary.json"
RECEIPT=DIRECTORY/"distribution.json"

def audit():
    measures=defaultdict(Counter)
    counts=Counter()
    stamp=signature()
    primary=folder()
    signed=data(UPSTREAM)
    _check_receipts(signed["index"],signed["receipts"])
    blocks={}
    base=data(OUT/"summary.json")
    for n in range(1,29):
        day=f"2025-02-{n:02}"
        for host in HOSTS:
            label="wiki" if host=="gpu04" else "filings"
            proc={}
            for arm in ["final","joint"]:
                filename=name(host,day,arm)
                p=DIRECTORY/filename
                initial=primary/filename
                check(signed["index"]["files"][host][initial.relative_to(HISTORY).as_posix()][1]==digest(initial),
                      "not the original run")
                a,b=read(initial),read(p)
                blocks[filename]=digest(p)
                check(b["build"]==stamp and all(a[k]==b[k] for k in ("arm","day","limit","host","input_sha256","pools")),
                      "configuration")
                check(a["hello"]["manifest"]==b["hello"]["manifest"] and a["host"]==host,"server")
                check(decisions(a)==decisions(b),"outcome or source changed")
                for round_id,block in enumerate((a,b)):
                    pid=block["hello"]["pid"]
                    check(proc.setdefault(round_id,pid)==pid,"unpaired workers")
                    first="final" if (n+round_id)%2 else "joint"
                    position="first" if first==arm else "second"
                    t=Counter(batch_ns=block["elapsed_ns"],requests=len(block["events"]))
                    for e in block["events"]:
                        check(len(e["tools"])==len(e["sql"])==len(e["ns"]),"steps")
                        for src,ns,sql in zip(e["tools"],e["ns"],e["sql"],strict=True):
                            if src:
                                check(ns==0 and sql is None,"hit with execution")
                                t["tool_hits"]+=1
                            else:
                                check(ns>0,"missing execution")
                                t["calls"]+=1
                                t["backend_ns"]+=ns
                                if sql is None: t["untimed"]+=1
                                else: t["measured_sql_ms"]+=sql
                    for key in ("all",label,"week/"+str(1+(n-1)//7),"day/"+day,"round/"+str(round_id+1),
                                "position/"+position,"day/"+day+"/"+label,label+"/"+position,
                                "round/"+str(round_id+1)+"/"+label):
                        measures[key+"/"+arm].update(t)
    for arm in ["final","joint"]:
        for rnd in [1,2]:
            cell=measures[f"round/{rnd}/{arm}"]
            check(cell["requests"]==50101 and cell["calls"]==base["counters"]["all"][arm+"_sql"],"count mismatch")
    for suffix in ("","/wiki","/filings"):
        for n in range(1,29):
            key=f"day/2025-02-{n:02}"+suffix
            counts["faster_days"+suffix]+=int(measures[key+"/joint"]["batch_ns"]<measures[key+"/final"]["batch_ns"])
    return dict(method="Paired daily reversal. Absolute times below sum both rounds. Divide by two for one pass.",
                upstream=digest(UPSTREAM),program=digest(Path(__file__)),build=stamp,blocks=blocks,totals=dict(measures),
                counts=dict(counts),verified_outputs=4*50101)

def publish(report,upload):
    save(SUMMARY,report)
    common={SUMMARY,UPSTREAM,Path(__file__).resolve(),ROOT/"repeat_cache_order.py"}
    groups={}
    for h in HOSTS:
        files={DIRECTORY/f for f in report["blocks"] if f.startswith(h+"_")}
        check(len(files)==56,"incomplete")
        for p in files: check(report["blocks"][p.name]==digest(p),"post-audit drift")
        groups[h]={p.relative_to(ROOT).as_posix():[p.stat().st_size,digest(p)] for p in sorted(common|files)}
    index=dict(version=6,files=groups,data="Paired order repeat. Same input, byte budget, SQL and visibility.")
    if RECEIPT.exists():
        old=data(RECEIPT)
        check(index==old["index"],"published contents changed")
        _check_receipts(index,old["receipts"])
    elif upload:
        for h in HOSTS: send(h,canon(index),False)
    else: raise FileNotFoundError(RECEIPT)
    receipts=[send(h,canon(index),True) for h in HOSTS]
    _check_receipts(index,receipts)
    save(RECEIPT,dict(index=index,receipts=receipts))
    return receipts

if __name__=="__main__":
    report=audit()
    print(report["counts"],flush=True)
    for k in ("round/1","round/2","all","wiki","filings","position/first","position/second"):
        print(k,[(a,round(report["totals"][k+"/"+a]["batch_ns"]/1e9,3)) for a in ("final","joint")],flush=True)
    print(publish(report,"--publish" in sys.argv))
