"""Compare paired, fixed tool requests on two real services, without model calls."""
import argparse
import json
import math
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import exp3_engine as eng
from run_exp3_multiscene import _load_dataset
from gpu04_client import RemoteTools


def stats(values):
    values = sorted(values)
    if not values:
        return None
    return {"median":round(statistics.median(values),3),
            "p95":round(values[math.ceil(.95*len(values))-1],3)}


def queries():
    _, docs, changes, events = _load_dataset()
    cases = {"sql":[], "rag":[]}
    for eid in ("E01","E05","E07","E10","E13","E17"):
        ov = events[eid]["online_visible"]
        active = eng.build_active_docs(docs,changes.get(eid, []))
        for kind in cases:
            for st in ov[kind+"_steps"][:2]:
                arg = (dict(sql=st["sql"], snapshot=ov["target_db"],permission=ov["permission"])
                       if kind=="sql" else dict(catalog=eng.sha256_json(active),query=st["query_text"],
                                               permission=st["rag_filters"]["permission"],
                                               filters=st["rag_filters"],top_k=8))
                cases[kind].append((eid+"/"+st["step_id"],arg))
    return cases


def measure(clients, mode, kind, work, phase, trace):
    barrier = threading.Barrier(len(clients)+1,timeout=30)
    def worker(i):
        rows = []
        client = clients[i]
        barrier.wait()
        for idx in range(i,len(work),len(clients)):
            label,args = work[idx]
            row = dict(backend=mode,tool=kind,phase=phase,workers=len(clients),index=idx,case=label)
            try:
                result = client.request(kind,**args)
                row.update(client.calls[-1])
                if kind=="sql":
                    if result["error"] or result["truncated"]:
                        raise ValueError("SQL failed or truncated")
                    row["result"] = eng.sha256_json([result["columns"],result["rows"]])
                else:
                    row["result"] = result["content_hash"]
                    if any(eng.PRIV_MAP[x["permission"]]>eng.PRIV_MAP[args["permission"]]
                           for x in result["items"]):
                        raise ValueError("permission mismatch")
                    row["evidence"] = sorted([x["doc_id"],x["version"],x["chunk_id"]]
                                             for x in result["items"] if x.get("source")!="reference")
            except Exception as exc:
                row["error"] = type(exc).__name__
            rows.append(row)
        return rows

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        jobs = [pool.submit(worker,i) for i in range(len(clients))]
        barrier.wait()
        start = time.perf_counter()
        rows = sorted([r for job in jobs for r in job.result()],key=lambda r:r["index"])
        elapsed = time.perf_counter()-start
    for r in rows:
        print(json.dumps(r),file=trace)
    trace.flush()
    ok = [r for r in rows if "error" not in r]
    summary = dict(phase=phase,backend=mode,tool=kind,workers=len(clients),n=len(rows),
                   errors=len(rows)-len(ok),rps=round(len(ok)/elapsed,3))
    for field in ("client_ms","service_ms","rerank_ms","background","reranked"):
        if any(field in r for r in ok):
            summary[field] = stats([r[field] for r in ok if field in r])
    return rows,summary


def run(out, repeats, levels):
    out.mkdir(exist_ok=False,parents=True)
    cases = queries()
    stacks, report, reference, conflicts = {}, [], {}, []
    try:
        for mode in ("light","scale"):
            flag = mode=="scale"
            owner = RemoteTools(out/mode/"0",scale=flag)
            stacks[mode] = [owner]
            for i in range(1,max(levels)):
                child = RemoteTools(out/mode/str(i),scale=flag,shared=owner)
                child.request("health")
                stacks[mode].append(child)
        with (out/"samples.jsonl").open("x",encoding="utf-8") as trace:
            for phase,workers in [("first",1),("warmup",max(levels)),*[("measure",n) for n in levels]]:
                for kind,items in cases.items():
                    work = items[:1] if phase=="first" else items if phase=="warmup" else items*repeats
                    for mode,clients in stacks.items():
                        rows,summary = measure(clients[:workers],mode,kind,work,phase,trace)
                        for r in rows:
                            if "error" in r:
                                conflicts.append([mode,r["case"],r["error"]])
                                continue
                            key = (kind,r["case"])
                            content = r["result"] if kind=="sql" else r["evidence"]
                            if content!=reference.setdefault(key,content):
                                conflicts.append([mode,r["case"],"cross-environment mismatch"])
                            if r["result"]!=reference.setdefault((mode,*key),r["result"]):
                                conflicts.append([mode,r["case"],"unstable response"])
                        report.append(summary)
                        print(json.dumps(summary),flush=True)
        (out/"summary.json").write_text(json.dumps(dict(results=report,conflicts=conflicts),indent=2))
        if conflicts:
            raise SystemExit(str(conflicts[:5]))
    finally:
        for clients in stacks.values():
            for client in reversed(clients):
                client.close()


if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--repeats",type=int,default=2)
    p.add_argument("--workers",nargs="+",type=int,default=[1,2,4])
    a = p.parse_args()
    if min(a.workers)<1 or max(a.workers)>4 or a.repeats<1:
        p.error("Use 1 to 4 workers and a positive repeat count")
    run(a.out,a.repeats,a.workers)
