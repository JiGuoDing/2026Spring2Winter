"""Finish interrupted UTC days atomically, using the identical signed worker.

The SSH connection only submits or checks a job. The worker owns its I/O.
"""
from pathlib import Path
from hashlib import sha256
from concurrent.futures import ThreadPoolExecutor
import json,subprocess,time,gzip,sys,shlex
from policies import dispatch,efficient
from policies.dispatch import SOURCE,pack,data,plans,order,name,check,digest,pin
from unified.remote import ROOT,WHEEL

H="gpu04"
PY="/data1/jgd/software/miniconda3/bin/python"
TAG="policy_days_20261228_1409"
LOCAL={dispatch:"99f838b32e281cda0bd9",efficient:"819262b98ab7e2071072"}
START=r'''
from pathlib import Path
import hashlib,subprocess,os,sys,pwd,socket
assert socket.gethostname()=="gpu04" and pwd.getpwuid(os.getuid()).pw_name=="jgd"
os.umask(0o077)
path=Path(sys.argv[1])
assert Path.cwd()==Path("/data1/jgd/workplace/agent_trace_dataset/phase2_20261225")
assert path.resolve()==Path.cwd()/path and len(path.parts)==2
payload=sys.stdin.buffer.read()
assert hashlib.sha256(payload).hexdigest()==sys.argv[2]
path.mkdir(parents=True,exist_ok=True)
if not (path/"pid").exists():
    with (path/"input").open("xb") as fp: fp.write(payload)
    with (path/"input").open("rb") as inp,(path/"output").open("xb") as out,(path/"stderr").open("xb") as err:
        p=subprocess.Popen(["nice","-n","15",sys.executable,"-B","-I","-u","-c",
            "import sys;exec(sys.stdin.buffer.read("+str(int(sys.argv[3]))+"))"],
            env=dict(os.environ,CUDA_VISIBLE_DEVICES="",OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1"),
            stdin=inp,stdout=out,stderr=err,start_new_session=True)
    with (path/"pid").open("x") as f: print(p.pid,file=f)
assert (path/"input").read_bytes()==payload
print((path/"pid").read_text().strip())
'''


def remote(cmd,raw=b""):
    p=subprocess.run(["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=15",H,
                      "cd "+ROOT+" && "+cmd],input=raw,stdout=subprocess.PIPE,check=True)
    return p.stdout


def key(runner,day):
    return TAG+"/"+LOCAL[runner]+"_"+day


def recover(runner,day):
    return runner is efficient or day[-2:] in ("13","25","28")


def base(runner):
    return runner.OUT/("complete_"+LOCAL[runner])


def launch():
    env=data(SOURCE/"dual/environment.json")[H]
    jobs=plans()
    for runner in (dispatch,efficient):
        check(runner.folder().name==LOCAL[runner],"unexpected build")
        code=runner.program()
        cal=data(runner.CAL)["daily"]
        for (host,day),rows in sorted(jobs.items()):
            if host!=H or not recover(runner,day): continue
            msg=dict(rows=rows,day=day,arms=order(day),cal=cal[H+"_"+day])
            raw=code+pack(dict(environment=env,wheel=WHEEL))+b"\n"+pack(msg)+b"\n"
            cmd=f"{PY} -B -I -c {shlex.quote(START)} {key(runner,day)} {sha256(raw).hexdigest()} {len(code)}"
            for attempt in range(3):
                try:
                    print(key(runner,day),remote(cmd,raw).decode().strip(),flush=True)
                    break
                except subprocess.CalledProcessError:
                    if attempt==2: raise
                    time.sleep(4)
            time.sleep(.4)


if __name__=="__main__": launch()
