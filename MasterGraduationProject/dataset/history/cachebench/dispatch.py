"""Re-execute all misses in both arms against the exact signed SQL deployments."""
import gzip,json,time,subprocess
from pathlib import Path
from collections import defaultdict
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor,as_completed
from scale.generate import OUT as SOURCE,HISTORY,BRANCHES,digest,data,live,canon
from unified.generate import pin
from unified.remote import ROOT,WHEEL,_send,_receive,_close
from cachebench.core import check,pack,LIMIT

HERE=Path(__file__).resolve().parent
OUT=HISTORY/"results/cache_feb_v5"
def program():
    return (HERE/"core.py").read_bytes()+b"\n"+(HERE/"node.py").read_bytes()

def evidence():
    m=data(SOURCE/"manifest.json")
    d=data(SOURCE/"dual/summary.json")
    check(d["manifest_sha256"]==digest(SOURCE/"manifest.json") and
          d["environment_sha256"]==digest(SOURCE/"dual/environment.json"),"signature")
    for k,h in m["files"].items(): check(digest(SOURCE/k)==h,"input "+k)
    return dict(program=sha256(program()).hexdigest(),client=digest(Path(__file__)),manifest=d["manifest_sha256"],
                env=d["environment_sha256"],limit=LIMIT)
def folder():
    return OUT/sha256(pack(evidence())).hexdigest()[:20]

def plans():
    result=defaultdict(list)
    last=("","")
    with gzip.open(SOURCE/"requests.jsonl.gz") as a,gzip.open(SOURCE/"bindings.jsonl.gz") as b:
        for x,y in zip(a,b,strict=True):
            r,s=json.loads(x),json.loads(y)
            check(r["id"]==s["id"] and r.keys()&s.keys()=={"id"} and last<(r["at"],r["id"]),"plan order")
            last=r["at"],r["id"]
            r.update(s)
            row={k:r[k] for k in ("id","tenant","at","intent","params","scope","steps","mode","object")}
            row["chain"]=r["intent"] in BRANCHES
            row["args"]=[live.params_for(r,t) for t in (r["steps"][:1] if row["chain"] else r["steps"])]
            result["gpu04" if r["scope"]=="wiki" else "gpu05",r["at"][:10]].append(row)
    check(sum(map(len,result.values()))==50101 and len(result)==56,"incomplete February")
    return result

def name(host,day,arm):
    return host+"_"+day+"_"+arm+".json.gz"

def read(p):
    return json.loads(gzip.decompress(p.read_bytes()))

def launch(host,meta,code):
    command=(f"cd {ROOT} && exec nice -n 15 env CUDA_VISIBLE_DEVICES='' OMP_NUM_THREADS=1 "
             "OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 /data1/jgd/software/miniconda3/bin/python "
             f"-B -I -u -c 'import sys;exec(sys.stdin.buffer.read({len(code)}))'")
    proc=subprocess.Popen(["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=20","-o",
                           "ServerAliveInterval=12","-o","ServerAliveCountMax=4",host,command],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE)
    try:
        proc.stdin.write(code)
        _send(proc,dict(environment=meta,wheel=WHEEL))
        hello=_receive(proc,host)
        check(hello["ready"]==host and hello["manifest"]==meta["manifest_sha256"],"handshake")
        return proc,hello
    except BaseException:
        _close(proc)
        raise

def run():
    clock=time.monotonic()
    stamp=evidence()
    dest=folder()
    dest.mkdir(parents=True,exist_ok=True)
    code=program()
    env=data(SOURCE/"dual/environment.json")
    batches=plans()
    def worker(host,tasks):
        stream,hello=launch(host,env[host],code)
        try:
            print("ready",host,hello["pid"],round(time.monotonic()-clock,1),flush=True)
            for day,arms in tasks:
                rows=batches[host,day]
                _send(stream,dict(rows=rows,day=day,arms=arms))
                for arm in arms:
                    obj=_receive(stream,host)
                    check((obj["host"],obj["day"],obj["arm"],obj["limit"])==(host,day,arm,LIMIT),"run")
                    check([e["id"] for e in obj["events"]]==[r["id"] for r in rows],"order")
                    obj.update(input_sha256=sha256(pack(rows)).hexdigest(),build=stamp,hello=hello)
                    pin(dest/name(host,day,arm),gzip.compress(pack(obj),compresslevel=4,mtime=0))
                    print(host,day,arm,len(rows),round(obj["elapsed_ns"]/1e9,2),round(time.monotonic()-clock,2),flush=True)
        finally: _close(stream)
    jobs=[]
    for host,count in [("gpu04",14),("gpu05",5)]:
        todo=[]
        for h,day in sorted(batches):
            if h!=host: continue
            order=["final","joint"] if int(day[-2:])%2 else ["joint","final"]
            remaining=[arm for arm in order if not (dest/name(host,day,arm)).exists()]
            if remaining: todo.append((day,remaining))
        for j in range(min(count,len(todo))): jobs.append((host,todo[j::count]))
    jobs.sort(key=lambda pair: pair[1][0][0])
    print("build",dest,"workers",len(jobs),flush=True)
    with ThreadPoolExecutor(max_workers=max(len(jobs),1)) as pool:
        tasks=[]
        for h,dates in jobs:
            tasks.append(pool.submit(worker,h,dates))
            time.sleep(.45)
            for t in tasks:
                if t.done(): t.result()
        for t in as_completed(tasks): t.result()
    check(stamp==evidence(),"changed")
    print("complete",round(time.monotonic()-clock,1),flush=True)

if __name__=="__main__": run()
