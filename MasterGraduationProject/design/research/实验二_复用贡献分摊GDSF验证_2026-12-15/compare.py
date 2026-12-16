"""Validate saved aggregate and request-paired results, print a compact comparison."""
from run import HERE, PREVIOUS, check_formal, u
import csv
import gzip
import json
import math
from pathlib import Path
import sys

args = [x for x in sys.argv[1:] if x != "--csv"]
folder = Path(args[0]) if args else HERE / "data"
table = []
labels = ("share", "gdsf", "cover", "on", "off", "equal")
traces, runs = {}, {}
for num in (4,5,6):
    for label in labels:
        stem = folder / f"v1_test_{num}_{label}"
        info = json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))
        assert info["stream"] == f"v1_test_{num}" and info["policy"] == label
        assert info["seed"] == 42 and info["updates"] == 200 and not info["shadow_enabled"]
        assert info["peak_total_bytes"] <= info["budget_bytes"] == 1064695
        if label == "on":
            assert check_formal(info) == info["formal_fields_checked"] == 33
        with gzip.open(stem.with_suffix(".csv.gz"),"rt",encoding="utf-8",newline="") as f:
            obs = [(int(i),float(ms),hit,int(acc),int(unsafe)) for i,ms,hit,acc,unsafe in list(csv.reader(f))[1:]]
        n = info["n_requests"]
        assert n == len(obs) == 15000 and all(i==r[0] for i,r in enumerate(obs))
        times = [r[1] for r in obs]
        assert round(math.fsum(times)/n,2) == info["fg_mean_ms"]
        assert math.isclose(math.fsum(times),info["fg_sum_ms"],abs_tol=1e-6)
        assert round(u._pct(times,95),2) == info["fg_p95_ms"]
        assert round(sum(r[3] for r in obs)*100/n,3) == info["accuracy_pct"]
        assert round(sum(r[4] for r in obs)*100/n,4) == info["unsafe_reuse_rate_pct"]
        assert sum(r[2]=="miss" for r in obs) == info["calls"]["resp_llm_calls"]
        if label in ("share","equal"):
            c = info["gdsf_checks"]
            assert c["max_sum_error"] <= 1e-12
            assert math.isclose(c["rag_hits"],c["rag_credit"],abs_tol=1e-9)
            assert round(100*c["rag_hits"]/(c["rag_hits"]+info["calls"]["rag_calls"]),3) == info["rag_bundle_hit_rate_pct"]
        else:
            refpath = PREVIOUS / "data" / stem.name
            ref = json.loads(refpath.with_suffix(".json").read_text(encoding="utf-8"))
            def stable(x):
                return {k:stable(v) for k,v in x.items() if k not in
                        ("mgmt_overhead_ms_total","shadow_audit_overhead_ms_total","hit_extra_ms")} if isinstance(x,dict) else x
            assert stable(info)==stable(ref), (num,label)
            with gzip.open(refpath.with_suffix(".csv.gz"),"rb") as base, gzip.open(stem.with_suffix(".csv.gz"),"rb") as fresh:
                assert base.read() == fresh.read(), (num,label)
        runs[num,label] = info
        traces[num,label] = obs

print("PASS: 99 baseline fields, all 270000 observations incl. 180000 exact matches to archived controls, budget, P95, means, correct, unsafe and response counts")
print("stream method mean p95(avg) pooled_p95 correct unsafe accuracy% unsafe% mgmt_ms/req plan rag act resp rollback")
for group in ((4,), (5,), (6,), (4,5,6)):
    pooled = {}
    for label in labels:
        rr = [runs[i,label] for i in group]
        obs = [v for i in group for v in traces[i,label]]
        pooled[label] = obs
        times = [v[1] for v in obs]
        n = len(times)
        a,b = sum(r[3] for r in obs), sum(r[4] for r in obs)
        mgmt = sum(r["scheduler_mgmt"]["mgmt_overhead_ms_total"] for r in rr) / n
        table.append(dict(stream=rr[0]["stream"] if len(rr)==1 else "all", policy=label,
                     n=n, mean_ms=round(math.fsum(times)/n,6),
                     avg_stream_p95_ms=round(sum(r["fg_p95_ms"] for r in rr)/len(rr),5),
                     pooled_p95_ms=round(u._pct(times,95),5), correct=a, unsafe=b,
                     accuracy_pct=round(a*100/n,6),unsafe_pct=round(b*100/n,6),
                     mgmt_ms_per_request=round(mgmt,6),
                     **{k:sum(r["calls"][k] for r in rr) for k in rr[0]["calls"]}))
        print(group[0] if len(group)==1 else 'all',label, f"{math.fsum(times)/n:.5f}",
              round(sum(r["fg_p95_ms"] for r in rr)/len(rr),3),round(u._pct(times,95),3),
              a,b,f"{100*a/n:.5f} {100*b/n:.5f} {mgmt:.5f}",
              *(sum(r["calls"][k] for r in rr) for k in ("plan_llm_calls","rag_calls","act_calls","resp_llm_calls")),
              sum(r["scheduler_mgmt"]["trial_rollbacks"] for r in rr))
    for ref in labels[1:]:
        label = "share"
        test,base = pooled[label],pooled[ref]
        pairs = list(zip(test,base,strict=True))
        diff = [y[1]-x[1] for x,y in pairs]
        total = math.fsum(diff)
        pct = 100*total/math.fsum(y[1] for y in base)
        gains = sum(x[2]!="miss" and y[2]=="miss" for x,y in pairs)
        losses = sum(x[2]=="miss" and y[2]!="miss" for x,y in pairs)
        assert gains-losses == sum(runs[i,ref]["calls"]["resp_llm_calls"]-runs[i,label]["calls"]["resp_llm_calls"] for i in group)
        print(label,"vs",ref, f"saved {total/n:.5f} ms {pct:.5f}%", "faster/slower",
              sum(d>1e-6 for d in diff),sum(d< -1e-6 for d in diff),"answer savings/losses",gains,losses)
        if len(group)>1:
            for tag,mode in [("hit_to_miss",0),("miss_to_hit",1),("miss_to_miss",2),("hit_to_hit",3)]:
                ds = [y[1]-x[1] for x,y in pairs if ((x[2]=="miss") != (y[2]=="miss") and mode == int(x[2]!="miss")) or
                      ((x[2]=="miss") == (y[2]=="miss") and mode == 2+int(x[2]!="miss"))]
                print(tag,len(ds),round(math.fsum(ds)/n,4))
for label in labels:
    rr = [runs[i,label] for i in (4,5,6)]
    print(label, "avg end KiB", {k:round(sum(r["final_pool_bytes"][k] for r in rr)/3072,2) for k in rr[0]["final_pool_bytes"]},
          "silent stale",sum(round(r["silent_stale_hit_rate_pct"]*150) for r in rr),
          "known stale",sum(round(r["known_stale_hit_rate_pct"]*150) for r in rr),
          "rag credits",sum(r.get("gdsf_checks",{}).get("hits_rag",0) for r in rr))
for label in ("share","equal"):
    cc = [runs[i,label]["gdsf_checks"] for i in (4,5,6)]
    print(label, {k:sum(c[k] for c in cc) for k in ("rag_hits","multi_provider_hits","hits_rag","rag_credit","largest_credit_sum")}, "max error",max(c["max_sum_error"] for c in cc))
if "--csv" in sys.argv:
    assert folder.resolve().is_relative_to(HERE)
    with (folder/"summary.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(table[0]))
        w.writeheader()
        w.writerows(table)
