"""Append-only supplement tied to the original workload index."""
import json
from pathlib import Path
from unified.distribute import send, HOSTS
from unified.generate import canon,save,digest,HISTORY
from expanded.generate import OUT as WORKLOAD
from rolling_inputs.adapter import OUT
from rolling_inputs.build import signed_source

def publish():
    receipt=json.loads((WORKLOAD/"distribution.json").read_bytes())
    parent,={r["index_sha256"] for r in receipt["receipts"]}
    from hashlib import sha256
    if sha256(canon(receipt["index"]).encode()).hexdigest()!=parent:
        raise ValueError("release mismatch")
    pair=json.loads((OUT/"pairs.json").read_bytes())
    result=json.loads((OUT/"audit.json").read_bytes())
    if pair["inputs"]!=signed_source()[1] or digest(OUT/"pairs.json")!=result["pair_sha256"]:
        raise ValueError("pair provenance")
    if not all(digest(HISTORY/p)==h for p,h in result["input_code"].items()):
        raise ValueError("code drift")
    here=Path(__file__).resolve().parent
    common=[here/"README.md",OUT/"audit.json",HISTORY/"expanded/案例核对.md"]
    pages=[OUT/"pairs.json",here/"adapter.py"]
    control=[here/"build.py",here/"read_pairs.py",Path(__file__)]
    control.extend(HISTORY/"results"/(name+".json") for name in pair["inputs"]["receipts"])
    files={host:{p.relative_to(HISTORY).as_posix():[p.stat().st_size,digest(p)]
              for p in common+(pages if host=="gpu04" else control)} for host in HOSTS}
    index=canon(dict(files=files,parent=parent,kind="revision_pair_input_and_validation",requests_generated=0))
    path=OUT/"distribution.json"
    if not path.exists():
        for h in HOSTS: send(h,index,False)
    elif canon(json.loads(path.read_bytes())["index"])!=index:
        raise ValueError("supplement drift")
    checks=[send(h,index,True) for h in HOSTS]
    save(path,dict(index=json.loads(index),receipts=checks))
    print(checks)

if __name__=="__main__":
    publish()
