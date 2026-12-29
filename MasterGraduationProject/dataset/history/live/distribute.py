"""Append-only dual-host distribution with verified historical runtime links."""
import argparse
import json
from live.generate import HERE,HISTORY,OUT,SOURCE,previous,canon,digest,save
from live.replay import require
from live import quality,overlap,transitions
from unified.distribute import HOSTS,send

def data(path):
    return json.loads(path.read_bytes())

def payload():
    trace=data(OUT/"dual/summary.json")
    q=data(OUT/"quality.json")
    o=data(OUT/"overlap.json")
    t=data(OUT/"transitions.json")
    manifest=data(OUT/"manifest.json")
    require(q["trace_sha256"]==o["trace"]==t["trace"]==trace["trace_sha256"]==digest(OUT/"dual/trace.jsonl.gz"),"trace")
    require(digest(OUT/"quality.json")==o["quality"] and digest(OUT/"precedents.jsonl.gz")==q["precedents_sha256"],"quality")
    require(q["code"]==digest(HERE/"quality.py") and o["script"]==digest(HERE/"overlap.py") and
            t["source"]==digest(HERE/"transitions.py"),"review code")
    require(trace["verified"]==manifest["count"] and trace["distributed"] and trace["no_application_cache"],"incomplete")
    env=data(OUT/"dual/environment.json")
    require(digest(OUT/"dual/environment.json")==trace["environment_sha256"] and
            digest(OUT/"manifest.json")==trace["manifest_sha256"],"manifest")
    for paths,base in [(manifest["files"],OUT),(manifest["input_sha256"],HISTORY),(trace["code"],HISTORY),
                      *((env[h]["files"],HISTORY) for h in HOSTS)]:
        for name,h in paths.items():
            require(digest(base/name)==h,"input drift "+name)
    common=[OUT/p for p in ("manifest.json","policy.json","quality.json","overlap.json","transitions.json",
                     "dual/summary.json","dual/environment.json")]
    common.extend([HERE/"README.md",previous.OUT/"distribution.json",HISTORY/"results/rolling_inputs_jan31/distribution.json"])
    wiki=[OUT/p for p in ("requests.jsonl.gz","objects.json","users.json")]
    wiki.extend(SOURCE/p for p in ("daily_capture.json.gz","objects_stream.json.gz"))
    sec=[OUT/p for p in ("bindings.jsonl.gz","precedents.jsonl.gz","dual/trace.jsonl.gz")]
    sec.extend([SOURCE/"finance_candidates.json",HISTORY/"unified/distribute.py",HISTORY/"expanded/quality.py"])
    sec.extend(HERE/(name+".py") for name in (
        "generate backend daily daily_build daily_pull finance finance_build graph language language_briefs "
        "objects_build objects_extract overlap quality reference remote remote_worker replay roster token_build "
        "token_extract transitions distribute test_daily test_finance test_language test_objects test_reference "
        "test_remote test_roster test_token_build test_workload").split())
    # Keep the named inputs of both runtime bundles reconstructable without
    # requiring the worker process or an active SSH connection.
    groups={"gpu04":common+wiki,"gpu05":common+sec}
    for host in HOSTS:
        groups[host].extend(HISTORY/p for p in env[host]["files"])
    return {h:{p.relative_to(HISTORY).as_posix():[p.stat().st_size,digest(p)] for p in sorted(set(paths))}
            for h,paths in groups.items()}

def publish(upload):
    target=OUT/"distribution.json"
    if upload:
        quality.verify()
        overlap.run()
        transitions.run()
    index=canon(dict(version=3,data="Development. Generated questions and arrivals on historical data. No cache.",files=payload()))
    if target.exists() or not upload:
        require(canon(data(target)["index"])==index,"different release")
    if upload:
        for h in HOSTS:
            print(send(h,index,False),flush=True)
    checked=[send(h,index,True) for h in HOSTS]
    require(payload()==json.loads(index)["files"],"drift during transfer")
    save(target,dict(index=json.loads(index),receipts=checked))
    print(checked)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--publish",action="store_true")
    publish(p.parse_args().publish)
