"""Store one immutable development build across gpu04 and gpu05. Only named files are sent."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from unified.generate import HISTORY, OUT, HERE, CATALOG, digest, save, canon
from unified.quality import verify

BASE="/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/unified_20261228/releases"
HOSTS=("gpu04","gpu05")
RECEIVER="""
import os,json,sys,hashlib,socket,pwd,shutil
from pathlib import Path
os.umask(0o077)
source=sys.stdin.buffer
def emit(x):
    print(json.dumps(x),flush=True)
def sha(b):
    return hashlib.sha256(b).hexdigest()
message=json.loads(source.readline())
host=message['host']
index=message['index'].encode()
assert host in ('gpu04','gpu05') and host==socket.gethostname() and pwd.getpwuid(os.getuid()).pw_name=='jgd'
assert sha(index)==message['id']
base=Path.cwd()/'releases'
assert base==Path('/data1/jgd/workplace/agent_trace_dataset/phase2_20261225/unified_20261228/releases')
assert base.resolve()==base and base.parent.stat().st_uid==os.getuid()
target=base/sha(index)
assert target.resolve()==target and shutil.disk_usage(base.parent).free>10**9
spec=json.loads(index)['files'][host]
wanted=[]
for name,(size,d) in spec.items():
    p=target/name
    assert p.resolve()==p and target in p.parents and '..' not in Path(name).parts
    if p.exists():
        assert p.is_file() and p.stat().st_size==size and sha(p.read_bytes())==d
    elif message['check']:
        raise FileNotFoundError(name)
    else:
        wanted.append(name)
emit(wanted)
def add(path,blob):
    if not path.exists():
        assert not message['check']
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
    assert path.resolve()==path and path.read_bytes()==blob
for key in wanted:
    size,h=spec[key]
    data=source.read(size)
    assert sha(data)==h
    add(target/key,data)
add(target/'INDEX.json',index)
emit(dict(host=host,path=str(target),files=len(spec),bytes=sum(x[0] for x in spec.values()),index_sha256=sha(index)))
"""


def payload():
    # Common receipts are small. Request and result bytes live on separate hosts.
    records=json.loads((OUT/"manifest.json").read_bytes())
    files={h:[] for h in HOSTS}
    for h in HOSTS:
        files[h]+=[OUT/"manifest.json",OUT/"quality.json",OUT/"policy.json"]
        for label in ("first48_dual","february_dual","february_local"):
            files[h]+=[OUT/label/"summary.json",OUT/label/"environment.json"]
    files["gpu04"] += [OUT/"requests.jsonl.gz",OUT/"calendar.json",OUT/"users.json"]
    files["gpu05"] += [OUT/"bindings.jsonl.gz",OUT/"examples.md"]
    files["gpu05"] += [OUT/x/"trace.jsonl.gz" for x in ("first48_dual","february_dual","february_local")]
    files["gpu05"] += list(HERE.glob("*.py"))+[HERE/"config.json",HERE/"README.md",HISTORY/"business/filings/reference.py"]
    files["gpu05"] += [HISTORY/k for k in records["input_sha256"]]
    files["gpu05"] += [p for p in CATALOG.parent.iterdir() if p.is_file()]
    files["gpu05"] += [HISTORY/"business"/e["sql_file"] for e in json.loads(CATALOG.read_bytes())["entries"].values()]
    return {h:{p.relative_to(HISTORY).as_posix():[p.stat().st_size,digest(p)] for p in sorted(set(paths))}
            for h,paths in files.items()}


def send(host,index,check):
    fingerprint=sha256(index.encode()).hexdigest()
    cmd=("cd "+BASE.rsplit("/",1)[0]+" && nice -n 15 python3 -I -B -u -c 'import sys;exec(sys.stdin.buffer.read("
         +str(len(RECEIVER.encode()))+"))'")
    args=["ssh","-T","-o","BatchMode=yes","-o","ConnectTimeout=10","-o","ServerAliveInterval=10",
          "-o","ServerAliveCountMax=3",host,cmd]
    available=json.loads(index)["files"][host]
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        proc.stdin.write(RECEIVER.encode())
        proc.stdin.write((canon(dict(host=host,index=index,id=fingerprint,check=check))+"\n").encode())
        proc.stdin.flush()
        wanted=json.loads(proc.stdout.readline())
        if not set(wanted)<=available.keys() or (check and wanted):
            raise ValueError("unrecognized transfer")
        for name in wanted:
            blob=(HISTORY/name).read_bytes()
            if sha256(blob).hexdigest()!=available[name][1]:
                raise ValueError("input changed")
            proc.stdin.write(blob)
        proc.stdin.flush()
        receipt=json.loads(proc.stdout.readline())
        proc.stdin.close()
        expected=dict(host=host,path=BASE+"/"+fingerprint,files=len(available),
                      bytes=sum(v[0] for v in available.values()),index_sha256=fingerprint)
        if proc.wait() or receipt!=expected:
            raise ValueError("incomplete storage receipt")
        return receipt


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--publish",action="store_true")
    args=parser.parse_args()
    verify()
    directory=OUT/"distribution.json"
    if args.publish:
        index=canon(dict(version=1,files=payload(),data="Development. Synthetic arrivals, real historical source data."))
        if directory.exists() and json.loads(directory.read_bytes())["index"]!=json.loads(index):
            raise ValueError("Existing build differs")
        for h in HOSTS:
            send(h,index,False)
    else:
        index=canon(json.loads(directory.read_bytes())["index"])
    checks=[send(h,index,True) for h in HOSTS]
    save(directory,dict(index=json.loads(index),receipts=checks))
    print(json.dumps(checks,indent=2))


if __name__=="__main__":
    main()
