"""Check the isolated validation, main replays and disjoint-cost sensitivity checks."""
from pilot import HERE, SHARE, base
import json, csv, gzip, math, statistics, argparse
from collections import defaultdict


def collect(directory,output=False):
    groups = defaultdict(list)
    rows=[]
    for part in ("validation","test","sensitivity/fit_0","sensitivity/fit_1"):
        for path in sorted((directory/part).glob("*.json")):
            r=json.loads(path.read_text(encoding="utf8"))
            m,s=r["policy"],r["stream"]
            trace=path.with_suffix(".csv.gz")
            assert r["seed"]==42 and r["peak_total_bytes"]<=r["budget_bytes"]==1064695
            assert not r["shadow_enabled"] and r["updates"]==200
            with gzip.open(trace,"rt",encoding="utf8",newline="") as f:
                obs=list(csv.DictReader(f))
            assert len(obs)==r["n_requests"]==15000 and all(int(v["stream_index"])==i for i,v in enumerate(obs))
            ms=[float(v["fg_ms"]) for v in obs]
            correct=sum(int(v["correct"]) for v in obs)
            bad=sum(int(v["unsafe"]) for v in obs)
            assert round(correct/150,3)==r["accuracy_pct"] and round(bad/150,4)==r["unsafe_reuse_rate_pct"]
            assert sum(v["response"]=="miss" for v in obs)==r["calls"]["resp_llm_calls"]
            assert math.isclose(math.fsum(ms),r["fg_sum_ms"],abs_tol=1e-6)
            assert round(base.u._pct(ms,95),2)==r["fg_p95_ms"] and round(math.fsum(ms)/15000,2)==r["fg_mean_ms"]
            if part=="test" and m in ("cover","equal"):
                with gzip.open(SHARE/"data"/trace.name,"rb") as old, gzip.open(trace,"rb") as fresh:
                    assert fresh.read()==old.read()
            groups[part,m].append((s,ms,correct,bad,r))
    def row(part,m,subset):
        t=[x for _,ms,*_ in subset for x in ms]
        n=len(t)
        rs=[v[-1] for v in subset]
        return dict(part=part,policy=m,stream="all" if len(rs)>1 else rs[0]["stream"],n=n,
            mean_ms=math.fsum(t)/n,avg_stream_p95=statistics.fmean(r["fg_p95_ms"] for r in rs),
            pooled_p95=base.u._pct(t,95),pooled_p99=base.u._pct(t,99),
            accuracy_pct=100*sum(v[2] for v in subset)/n,unsafe_pct=100*sum(v[3] for v in subset)/n,
            unsafe=sum(v[3] for v in subset),correct=sum(v[2] for v in subset),
            mgmt_ms=sum(r["scheduler_mgmt"]["mgmt_overhead_ms_total"] for r in rs)/n,
            **{k:sum(r["calls"][k] for r in rs) for k in rs[0]["calls"]})
    assert sum(len(rr) for rr in groups.values()) == 51
    for (part,m),items in groups.items():
        for item in items:
            rows.append(row(part,m,[item]))
        if part!="validation":
            assert {v[0] for v in items} == {"v1_test_4","v1_test_5","v1_test_6"}
            rows.append(row(part,m,items))
        vals=rows[-1]
        print(part,m,*(round(v,5) if isinstance(v,float) else v for v in list(vals.values())[4:]))
    print("PASS 51 runs, 765000 rows, 90000 identical prior baseline observations")
    for ref in ("cover","equal","group","global","residual","avoided_share"):
        rows1=groups["test","avoided"]
        rows0=groups["test",ref]
        ds=[b-a for (sa,aa,*_),(sb,bb,*_) in zip(rows1,rows0,strict=True)
            for a,b in zip(aa,bb,strict=True) if sa==sb]
        assert len(ds)==45000
        print("avoided vs",ref,"ms saved",round(statistics.fmean(ds),5),"pct",round(100*math.fsum(ds)/sum(x[-1]["fg_sum_ms"] for x in rows0),5),
             "faster",sum(x>1e-6 for x in ds),"slower",sum(x< -1e-6 for x in ds))
    for k in (0,1):
        p="sensitivity/fit_"+str(k)
        for m in ("group","avoided"):
            print(p,m, "reduction %",100*(1-sum(x[-1]["fg_sum_ms"] for x in groups[p,m])/sum(x[-1]["fg_sum_ms"] for x in groups[p,"cover"])))
    if output:
        with (directory/"summary.csv").open("x",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=rows[0].keys())
            w.writeheader()
            w.writerows(rows)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--folder",type=base.Path,default=HERE)
    p.add_argument("--csv",action="store_true")
    a=p.parse_args()
    assert a.folder.resolve().is_relative_to(HERE)
    collect(a.folder,a.csv)
