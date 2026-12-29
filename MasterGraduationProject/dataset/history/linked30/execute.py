"""Execute new requests only. One single-threaded process for each business domain."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from time import monotonic
import argparse
import msvcrt

from linked30 import plan
from linked30.plan import PRIVATE, HISTORY, build, read, lines, pin, digest, load_lines, require

WIDTH = 32


def implementation(domain):
    if domain=="wiki":
        from linked30 import wiki
        return wiki
    require(domain=="filings", "unsupported domain")
    from linked30 import finance
    return finance


def origin(domain):
    doc = read(PRIVATE/"plan.json")
    require(doc["old"]==plan.PIN and doc["program"]==digest(Path(plan.__file__)), "plan changed")
    require(all(digest(PRIVATE/k)==v for k,v in doc["hashes"].items()), "input changed")
    family = "pages" if domain=="wiki" else "reports"
    names = [f"{d}/{family}.py" for d in ("affinity","continuity")]
    names += ["linked30/execute.py","linked30/plan.py","affinity/workflows.py",
              "linked30/wiki.py" if domain=="wiki" else "linked30/finance.py"]
    src = dict(domain=domain,plan=digest(PRIVATE/"plan.json"),width=WIDTH,
               code={name:digest(HISTORY/name) for name in names},host="local",cache=False)
    req = [r for r in load_lines(PRIVATE/"scheduled.jsonl.gz") if r["scope"]==domain]
    require(len(req)==doc["by_domain"][domain], "request count")
    return req,src


def run(domain):
    start = monotonic()
    req,src = origin(domain)
    folder = PRIVATE/domain
    blocks = folder/"blocks"
    blocks.mkdir(parents=True,exist_ok=True)
    pin(folder/"inputs.json",build.encode(src))
    print("opening",domain,len(req),flush=True)
    outcomes,chain,tools = Counter(),Counter(),Counter()
    module = implementation(domain)
    checks = []
    with module.Engine() as engine:
        for i in range(0,len(req),WIDTH):
            part = req[i:i+WIDTH]
            path = blocks/f"{i:05}.jsonl.gz"
            meta = blocks/f"{i:05}.json"
            if not path.exists():
                traces = [engine.run(r) for r in part]
                lines(path,traces)
            batch = load_lines(path)
            for r,t in zip(part,batch,strict=True):
                require(module.verify(r,t), "independent check")
                require(r["id"]==t["id"] and r["at"]==t["at"] and
                        t["derived"]["source_request"]==r["source_request"], "unbound trace")
                outcomes[t["status"]]+=1
                chain[t["derived"]["follow_up"]]+=1
                for s in t["steps"]:
                    if s["sql_calls"]:
                        tools[s["tool"]]+=1
            proof = dict(offset=i,count=len(batch),sha256=digest(path))
            pin(meta,build.encode(proof))
            checks.append(proof)
            print(domain,i+len(part),len(req),round(monotonic()-start,2),flush=True)
    require(origin(domain)[1]==src,"runtime changed")
    result = dict(source=src,blocks=checks,requests=len(req),outcomes=outcomes,chain=chain,
                  sql_calls=sum(tools.values()),tools=tools)
    pin(folder/"summary.json",build.encode(result))
    print("completed",domain,outcomes,chain,sum(tools.values()),round(monotonic()-start,2),flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("domain", choices=("wiki","filings"))
    scope = parser.parse_args().domain
    with (PRIVATE/(scope+".lock")).open("a+b") as file:
        file.seek(0)
        msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        run(scope)
