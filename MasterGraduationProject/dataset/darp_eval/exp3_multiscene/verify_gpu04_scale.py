"""Tool integration only. No model calls, experiment runner, or changes to frozen data."""
import argparse
import json
from pathlib import Path
import exp3_engine as eng
from run_exp3_multiscene import _load_dataset, _make_executor, _score_run


def content(result):
    return eng._strip_non_deterministic_fields(result)


def validate(out, ids):
    out.mkdir(parents=True, exist_ok=False)
    c, docs, changes, events = _load_dataset()
    light, scale = [_make_executor(c,docs,changes,True,mode,out) for mode in (True,"scale")]
    api = scale.retriever
    print(api.status,flush=True)
    report = []
    try:
        for eid in ids or sorted(events):
            ov = events[eid]["online_visible"]
            active = eng.build_active_docs(docs, changes.get(eid,[]))
            index = {i["doc_id"]:i for i in active}
            errors = []
            def check(ok, msg):
                if not ok:
                    errors.append(msg)

            def run(x, method):
                return x.run_event(online_visible=ov, arm=method, mode="controlled")

            baseline = run(light, "Full-Reexec")
            full = run(scale, "Full-Reexec")
            initial = len(api.calls)
            cached = run(scale, "DARP")
            requests = api.calls[initial:]
            # Score only after all three online tool sequences have returned.
            truth = events[eid]["eval_only"]
            check(full["active_branches"]==truth["expected_branches_target"], "branch contract")
            # Offline audit only. Never forward the answers or evidence lists to a service.
            sql_checks = {}
            for version, steps, snapshot in [("v0", ov["sql_steps"], ov["base_db"]),
                                             ("target", truth["target_sql_steps"], ov["target_db"])]:
                expected = {s["step_id"]:s["result_hash"] for s in truth["truth_"+version]}
                check(set(expected)=={s["step_id"] for s in steps},version+":steps")
                for st in steps:
                    ans = scale._execute_sql(eng.EXP_DIR/snapshot,st["sql"],ov["permission"])
                    digest = eng.sha256_json({"columns":ans["columns"],"rows":ans["rows"]})
                    check(not ans["error"] and not ans["truncated"] and digest==expected[st["step_id"]],
                          version+":sql:"+st["step_id"])
                sql_checks[version] = len(steps)
            for label,res in [("light",baseline),("full",full),("cache",cached)]:
                score = _score_run(res, truth)
                check(score["quality_pass"],label+":quality")
                check(res["active_branches"]==baseline["active_branches"],label+":branches")
                check(content(res["sql_results"])==content(baseline["sql_results"]),label+":sql")
                for step, expected in truth["expected_doc_hits_target"].items():
                    actual = res["rag_results"].get(step,{}).get("doc_ids",[])
                    check(set(expected)<=set(actual),label+":missing:"+step)
                for step,r in res["rag_results"].items():
                    for item in r["items"]:
                        key = item["doc_id"]
                        check(eng.PRIV_MAP[item["permission"]]<=eng.PRIV_MAP[ov["permission"]],label+":permission")
                        if key in index:
                            doc = index[key]
                            check(item["version"]==doc["version"] and any(
                                ch["chunk_id"]==item["chunk_id"] and ch["text"]==item["text"]
                                for ch in doc["chunks"]),label+":version:"+key)
                        else:
                            check(item.get("source")=="reference" and item["version"]==1,label+":unknown:"+key)
            for step,res in cached["rag_results"].items():
                check(content(res)==content(full["rag_results"].get(step)), "cache:content:"+step)
            metrics = {}
            for kind in ("sql","rag"):
                executed = len(cached["log"][kind+"_executed"])
                warm = len(ov[kind+"_steps"])
                check(sum(t["tool"]==kind for t in requests)==warm+executed,kind+":requests")
                metrics[kind] = dict(warm=warm, executed=executed, hits=len(cached["log"][kind+"_reused"]),
                                     full=len(full["log"][kind+"_executed"]))
            row = dict(event=eid,errors=errors,branches=full["active_branches"],
                       sql_checks=sql_checks, evidence_steps=len(truth["expected_doc_hits_target"]),**metrics)
            report.append(row)
            with (out/"checks.jsonl").open("a",encoding="utf-8") as f:
                print(json.dumps(row),file=f)
            print(eid,errors or "OK",flush=True)
        print("passed",sum(not x["errors"] for x in report),"/",len(report))
        if any(x["errors"] for x in report):
            raise SystemExit(1)
    finally:
        api.close()
        light.retriever.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--events",nargs="*")
    args = p.parse_args()
    validate(args.out,args.events)
