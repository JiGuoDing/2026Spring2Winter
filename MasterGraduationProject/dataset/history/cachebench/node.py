"""CPU-only SSH process. Only this code and input plans are sent to the signed runtime."""
import os,sys,pwd,socket
from pathlib import Path
from bisect import bisect_right
from hashlib import sha256
from datetime import datetime,time
import json,zipfile

def require(ok,msg):
    if not ok: raise ValueError(msg)

def checked(p,h):
    require(p.resolve()==p and p.is_file() and sha256(p.read_bytes()).hexdigest()==h,str(p))

class Provider:
    def __init__(self,backend,wiki):
        self.b=backend
        self.iswiki=wiki
        self.rules=backend.base.rules if wiki else backend.rules
        if not wiki:
            docs,amendments,_,_=backend.data
            require(all(d[4].time()==time.min for d in docs) and
                    all(t.time()==time.min for times in amendments.values() for t in times),"non-midnight publication")

    def state(self,r):
        at=datetime.fromisoformat(r["at"][:-1])
        require((r["scope"]=="wiki")==self.iswiki,"wrong host")
        allow=any(owner==r["tenant"] and domain==r["scope"]
                  and datetime.fromisoformat(lo)<=at<datetime.fromisoformat(hi)
                  for owner,domain,lo,hi in self.rules)
        date=r["at"][:10]
        if r["mode"]=="arrival":
            return allow,(date,bisect_right(self.b.base.change_times,at))
        require(r["mode"]==("daily" if self.iswiki else "filings"),"clock")
        return allow,date

    def call(self,r,i,args,steps):
        tool=r["steps"][i]
        scope,tenant,at=r["object"],r["tenant"],r["at"]
        if self.iswiki:
            if i and r["chain"]:
                return self.b.execute(tool,r["args"][0],at,tenant,scope,prior=steps[0])
            return self.b.execute(tool,args,at,tenant,scope)
        return self.b.execute(tool,dict(args,portfolio=scope),at,tenant)

def main():
    out=os.fdopen(os.dup(1),"w",encoding="utf8")
    os.dup2(2,1)
    def send(obj): print(json.dumps(obj,separators=(",",":"),allow_nan=False),file=out,flush=True)
    meta=json.loads(sys.stdin.buffer.readline())
    env=meta["environment"]
    root=Path.cwd()
    h=socket.gethostname()
    require(h==env["host"] and h in ("gpu04","gpu05") and pwd.getpwuid(os.getuid()).pw_name=="jgd"
        and str(root)=="/data1/jgd/workplace/agent_trace_dataset/phase2_20261225","host")
    os.umask(0o077)
    path=Path(env["directory"])
    require(path==root/"scale_20261228"/env["manifest_sha256"],"location")
    checked(path/"MANIFEST.json",env["manifest_sha256"])
    require(json.loads((path/"MANIFEST.json").read_bytes())==env["files"],"manifest")
    for name,digest in env["files"].items(): checked(path/name,digest)
    runtime=Path(env["runtime"])
    require(runtime.resolve().is_relative_to(root),"runtime")
    wheel=runtime.parent/meta["wheel"]
    checked(wheel,env["wheel_sha256"])
    with zipfile.ZipFile(wheel) as src:
        for item in src.infolist():
            if not item.is_dir(): checked(runtime/item.filename,sha256(src.read(item)).hexdigest())
    sys.path[:0]=[str(runtime),str(path)]
    import duckdb
    require(duckdb.__version__==env["duckdb"] and Path(duckdb.__file__).resolve().is_relative_to(runtime),"engine")
    wiki=h=="gpu04"
    if wiki:
        from scale.wiki import Backend
        backend=Backend(root=root)
    else:
        from scale.finance import Backend
        backend=Backend(portable_dir=Path(env["source_directory"]))
    try:
        require(backend.sql_hashes==env["sql_hashes"] and backend.source_hashes==env["source_hashes"],"source drift")
        require(backend.db.execute("select current_setting('threads')").fetchone()[0]==1,"threads")
        provider=Provider(backend,wiki)
        send(dict(ready=h,manifest=env["manifest_sha256"],pid=os.getpid()))
        for line in sys.stdin.buffer:
            batch=json.loads(line)
            for arm in batch["arms"]:
                evidence=run_day(batch["rows"],provider,arm)
                send(dict(host=h,day=batch["day"],**evidence))
    finally:
        backend.close()

if __name__=="__main__": main()
